"""Ingestion pipeline: connector -> clean -> chunk -> embed -> store.

Documents always become normalized KnowledgeDocuments before anything else
touches them. Storing new knowledge invalidates the semantic cache so stale
answers are never served after the corpus changes.
"""
from __future__ import annotations

from app.application.chunking import chunk_text
from app.config import Settings
from app.domain.models import KnowledgeDocument
from app.domain.ports import IEmbeddingProvider, IKnowledgeStore, ISemanticCache, IConnector


class IngestionService:
    def __init__(self, *, settings: Settings, connectors: list[IConnector],
                 embedder: IEmbeddingProvider, store: IKnowledgeStore,
                 cache: ISemanticCache) -> None:
        self._s = settings
        self._connectors = connectors
        self._embedder = embedder
        self._store = store
        self._cache = cache

    def ingest_uri(self, uri: str) -> list[KnowledgeDocument]:
        connector = next((c for c in self._connectors if c.can_handle(uri)), None)
        if connector is None:
            raise ValueError(f"No enabled connector handles: {uri}")
        docs = connector.load(uri)
        changed = [doc for doc in docs if self._process(doc)]
        if changed:
            self._cache.invalidate_all()   # corpus changed -> stale cache must go
        return docs

    def _process(self, doc: KnowledgeDocument) -> bool:
        """Embed + store. Idempotent on URI: unchanged content is a no-op,
        changed content bumps the version. Returns True if the store changed."""
        existing = self._store.get(doc.id)
        if existing and existing.content_hash == doc.content_hash:
            doc.version = existing.version
            doc.chunks = existing.chunks
            return False
        if existing:
            doc.version = existing.version + 1
        doc.chunks = chunk_text(
            doc_id=doc.id, text=doc.text,
            chunk_size=self._s.chunking.chunk_size,
            overlap=self._s.chunking.overlap,
        )
        embeddings = self._embedder.embed([c.text for c in doc.chunks])
        for chunk, emb in zip(doc.chunks, embeddings):
            chunk.embedding = emb
        self._store.upsert(doc)
        return True
