"""Weighted fusion of BM25 and vector results (normalized score blend)."""
from __future__ import annotations

from app.constants import HYBRID_POOL_MULTIPLIER
from app.domain.models import RetrievedChunk
from app.domain.ports import IRetriever


class HybridRetriever:
    def __init__(self, bm25: IRetriever, vector: IRetriever,
                 bm25_weight: float, vector_weight: float) -> None:
        self._bm25 = bm25
        self._vector = vector
        self._wb = bm25_weight
        self._wv = vector_weight

    def retrieve(self, *, query: str, query_embedding: list[float],
                 top_k: int) -> list[RetrievedChunk]:
        pool = top_k * HYBRID_POOL_MULTIPLIER
        b = self._bm25.retrieve(query=query, query_embedding=query_embedding, top_k=pool)
        v = self._vector.retrieve(query=query, query_embedding=query_embedding, top_k=pool)
        fused: dict[str, RetrievedChunk] = {}
        for rc in b:
            fused[rc.chunk.id] = rc.model_copy(update={"score": self._wb * rc.score})
        for rc in v:
            if rc.chunk.id in fused:
                fused[rc.chunk.id].score += self._wv * rc.score
            else:
                fused[rc.chunk.id] = rc.model_copy(update={"score": self._wv * rc.score})
        return sorted(fused.values(), key=lambda r: r.score, reverse=True)[:top_k]
