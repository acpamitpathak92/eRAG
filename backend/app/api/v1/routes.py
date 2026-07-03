"""REST API v1. Consistent envelope, validation, error handling."""
from __future__ import annotations

import logging
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File

from app.api.v1.schemas import ApiResponse, ChatRequest, IngestRequest, LoginRequest, answer_to_dict
from app.auth import create_token, require_admin, revoke, verify_credentials
from app.container import get_container

log = logging.getLogger("ekip")
router = APIRouter(prefix="/api/v1")


# ── public ────────────────────────────────────────────────────────────────────

@router.get("/health", response_model=ApiResponse)
def health() -> ApiResponse:
    return ApiResponse(data={"status": "ok"})


@router.get("/config", response_model=ApiResponse)
def config() -> ApiResponse:
    c = get_container()
    s = c.settings
    providers = s.llm.providers or [s.llm.provider]
    return ApiResponse(data={
        "llm_configured": providers,
        "llm_active":     type(c.llm).__name__,
        "embeddings":     s.embeddings.provider,
        "retrieval":      s.retrieval.strategy,
        "cache":          s.cache.provider,
        "connectors":     s.connectors.enabled,
    })


@router.post("/chat", response_model=ApiResponse)
def chat(req: ChatRequest) -> ApiResponse:
    try:
        answer = get_container().pipeline().answer(req.query)
        return ApiResponse(data=answer_to_dict(answer))
    except Exception as exc:  # pragma: no cover
        log.exception("chat failed")
        raise HTTPException(status_code=500, detail=str(exc))


@router.get("/knowledge", response_model=ApiResponse)
def list_knowledge() -> ApiResponse:
    docs = get_container().store.all_documents()
    return ApiResponse(data=[{
        "id": d.id, "title": d.title, "source": d.source,
        "version": d.version, "chunks": len(d.chunks), "uri": d.uri,
    } for d in docs])


@router.get("/connectors", response_model=ApiResponse)
def connectors() -> ApiResponse:
    return ApiResponse(data=[c.name for c in get_container().connectors])


# ── auth ──────────────────────────────────────────────────────────────────────

@router.post("/auth/login", response_model=ApiResponse)
def login(req: LoginRequest) -> ApiResponse:
    if not verify_credentials(req.username, req.password):
        raise HTTPException(status_code=401, detail="Invalid username or password.")
    return ApiResponse(data={"token": create_token()})


@router.post("/auth/logout", response_model=ApiResponse)
def logout(authorization: str = "") -> ApiResponse:
    from fastapi import Header
    token = authorization.removeprefix("Bearer ").strip()
    revoke(token)
    return ApiResponse(data={"status": "logged out"})


# ── admin — knowledge management (require login) ──────────────────────────────

@router.post("/knowledge/upload", response_model=ApiResponse,
             dependencies=[Depends(require_admin)])
async def upload_file(file: UploadFile = File(...)) -> ApiResponse:
    """Accept a file upload from the browser, save it to knowledge/sources/,
    then auto-ingest. The connector is chosen automatically from the extension."""
    c = get_container()
    sources_dir = Path(c.settings.store.root) / "sources"
    sources_dir.mkdir(parents=True, exist_ok=True)

    filename = file.filename or "upload"
    dest = sources_dir / filename
    content = await file.read()
    dest.write_bytes(content)
    log.info("Uploaded file saved: %s (%d bytes)", dest, len(content))

    try:
        docs = c.ingestion.ingest_uri(str(dest))
        return ApiResponse(data={"file": filename, "ingested": [
            {"id": d.id, "title": d.title, "chunks": len(d.chunks)} for d in docs
        ]})
    except ValueError as exc:
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/knowledge/ingest", response_model=ApiResponse,
             dependencies=[Depends(require_admin)])
def ingest(req: IngestRequest) -> ApiResponse:
    try:
        docs = get_container().ingestion.ingest_uri(req.uri)
        return ApiResponse(data={"ingested": [
            {"id": d.id, "title": d.title, "chunks": len(d.chunks)} for d in docs
        ]})
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/knowledge/ingest-all", response_model=ApiResponse,
             dependencies=[Depends(require_admin)])
def ingest_all() -> ApiResponse:
    """Ingest every supported file found under knowledge/sources/."""
    c = get_container()
    sources_dir = Path(c.settings.store.root) / "sources"
    if not sources_dir.is_dir():
        raise HTTPException(
            status_code=404,
            detail=f"Sources directory not found: {sources_dir}.",
        )
    ingested: list[dict] = []
    errors:   list[dict] = []
    for path in sorted(sources_dir.glob("*")):
        if not path.is_file():
            continue
        if not any(conn.can_handle(str(path)) for conn in c.connectors):
            continue
        try:
            docs = c.ingestion.ingest_uri(str(path))
            for d in docs:
                ingested.append({
                    "id": d.id, "title": d.title,
                    "source": d.source, "chunks": len(d.chunks), "version": d.version,
                })
        except Exception as exc:
            log.warning("ingest-all: failed on %s — %s", path.name, exc)
            errors.append({"file": path.name, "error": str(exc)})
    return ApiResponse(data={"ingested": ingested, "errors": errors})


@router.post("/knowledge/{doc_id}/reingest", response_model=ApiResponse,
             dependencies=[Depends(require_admin)])
def reingest(doc_id: str) -> ApiResponse:
    """Re-fetch and re-ingest a document using its stored URI."""
    c = get_container()
    doc = c.store.get(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail=f"Document {doc_id!r} not found.")
    try:
        docs = c.ingestion.ingest_uri(doc.uri)
        return ApiResponse(data={"reingested": [
            {"id": d.id, "title": d.title, "version": d.version, "chunks": len(d.chunks)}
            for d in docs
        ]})
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/knowledge/{doc_id}", response_model=ApiResponse,
               dependencies=[Depends(require_admin)])
def delete_knowledge(doc_id: str) -> ApiResponse:
    c = get_container()
    doc = c.store.get(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail=f"Document {doc_id!r} not found.")
    c.store.delete(doc_id)
    c.cache.invalidate_all()
    log.info("Admin deleted document %r (%s)", doc.title, doc_id)
    return ApiResponse(data={"deleted": doc_id, "title": doc.title})
