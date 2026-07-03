"""Semantic retrieval via cosine similarity over precomputed chunk embeddings."""
from __future__ import annotations

import numpy as np

from app.domain.models import RetrievedChunk
from app.domain.ports import IKnowledgeStore


class VectorRetriever:
    def __init__(self, store: IKnowledgeStore) -> None:
        self._store = store
        self._chunks = [c for c in store.all_chunks() if c.embedding]
        self._doc_meta = {d.id: (d.title, d.uri) for d in store.all_documents()}
        if self._chunks:
            m = np.array([c.embedding for c in self._chunks], dtype=float)
            norms = np.linalg.norm(m, axis=1, keepdims=True)
            norms[norms == 0] = 1.0
            self._matrix = m / norms
        else:
            self._matrix = np.zeros((0, 1))

    def retrieve(self, *, query: str, query_embedding: list[float],
                 top_k: int) -> list[RetrievedChunk]:
        if not self._chunks:
            return []
        q = np.array(query_embedding, dtype=float)
        q = q / (np.linalg.norm(q) or 1.0)
        sims = self._matrix @ q
        top = np.argsort(-sims)[:top_k]
        out = []
        for i in top:
            score = float(sims[i])
            if score <= 0:
                continue
            c = self._chunks[i]
            title, uri = self._doc_meta.get(c.doc_id, ("", ""))
            out.append(RetrievedChunk(chunk=c, score=score, doc_title=title, doc_uri=uri))
        return out
