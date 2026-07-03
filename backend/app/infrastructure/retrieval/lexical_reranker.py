"""Lightweight reranker: blends retrieval score with query-term coverage.

Coverage is the more reliable signal under a weak/offline embedder, so it is
weighted equally with the upstream retrieval score by default. Both weights
are configurable via RetrievalCfg (rerank_score_weight / rerank_coverage_weight).
The blended value is written back into each chunk's score because downstream
CRAG support and the confidence gate both read RetrievedChunk.score — the
reranker is the ranking authority.

A real deployment swaps in a cross-encoder; the IReranker shape stays identical.
"""
from __future__ import annotations

from app.constants import (
    MIN_WORD_LEN,
    RERANK_COVERAGE_WEIGHT,
    RERANK_SCORE_WEIGHT,
    STOP_WORDS_RERANK,
    TOKEN_PATTERN,
)
from app.domain.models import RetrievedChunk


class LexicalReranker:
    def __init__(
        self,
        score_weight: float = RERANK_SCORE_WEIGHT,
        coverage_weight: float = RERANK_COVERAGE_WEIGHT,
    ) -> None:
        self._score_w = score_weight
        self._coverage_w = coverage_weight

    def rerank(self, *, query: str, candidates: list[RetrievedChunk],
               top_n: int) -> list[RetrievedChunk]:
        q_terms = {
            w for w in TOKEN_PATTERN.findall(query.lower())
            if w not in STOP_WORDS_RERANK and len(w) >= MIN_WORD_LEN
        }
        if not q_terms:
            return candidates[:top_n]
        rescored = []
        for rc in candidates:
            terms = set(TOKEN_PATTERN.findall(rc.chunk.text.lower()))
            coverage = len(q_terms & terms) / len(q_terms)
            blended = round(self._score_w * rc.score + self._coverage_w * coverage, 4)
            rescored.append(rc.model_copy(update={"score": blended}))
        rescored.sort(key=lambda r: r.score, reverse=True)
        return rescored[:top_n]
