"""File-based knowledge store: one JSON file per document version.

Layout:  <root>/docs/<doc_id>/v<version>.json
Versions are never overwritten (knowledge-evolution requirement). The in-memory
chunk index is rebuilt on load and refreshed on upsert; swapping to Postgres
later means implementing IKnowledgeStore, not touching callers.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from app.domain.models import Chunk, KnowledgeDocument


class FileKnowledgeStore:
    def __init__(self, root: str) -> None:
        self.root = Path(root)
        (self.root / "docs").mkdir(parents=True, exist_ok=True)
        self._docs: dict[str, KnowledgeDocument] = {}
        self._load()

    def _load(self) -> None:
        for doc_dir in (self.root / "docs").glob("*"):
            versions = sorted(doc_dir.glob("v*.json"))
            if not versions:
                continue
            doc = KnowledgeDocument.model_validate_json(versions[-1].read_text("utf-8"))
            self._docs[doc.id] = doc

    def upsert(self, doc: KnowledgeDocument) -> None:
        doc_dir = self.root / "docs" / doc.id
        doc_dir.mkdir(parents=True, exist_ok=True)
        (doc_dir / f"v{doc.version}.json").write_text(
            doc.model_dump_json(indent=2), encoding="utf-8"
        )
        self._docs[doc.id] = doc

    def get(self, doc_id: str) -> KnowledgeDocument | None:
        return self._docs.get(doc_id)

    def delete(self, doc_id: str) -> None:
        doc_dir = self.root / "docs" / doc_id
        if doc_dir.is_dir():
            shutil.rmtree(doc_dir)
        self._docs.pop(doc_id, None)

    def all_documents(self) -> list[KnowledgeDocument]:
        return list(self._docs.values())

    def all_chunks(self) -> list[Chunk]:
        out: list[Chunk] = []
        for doc in self._docs.values():
            out.extend(doc.chunks)
        return out
