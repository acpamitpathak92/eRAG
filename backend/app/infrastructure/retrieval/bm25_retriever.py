"""Keyword retrieval via BM25 over chunk text.

Small-corpus note: BM25 IDF can go negative for terms present in most docs,
which would sink otherwise-relevant chunks. We therefore (a) keep the top-k by
raw score without a hard >0 cut, (b) min-max normalize the kept scores to
[0,1], and (c) drop only candidates with literally zero query-term overlap.
"""
from __future__ import annotations

from rank_bm25 import BM25Okapi

from app.constants import BM25_FLOOR_SCORE, TOKEN_PATTERN
from app.domain.models import RetrievedChunk
from app.domain.ports import IKnowledgeStore


def _tok(s: str) -> list[str]:
    return TOKEN_PATTERN.findall(s.lower())


class BM25Retriever:
    def __init__(self, store: IKnowledgeStore) -> None:
        self._chunks = store.all_chunks()
        corpus = [_tok(c.text) for c in self._chunks] or [[""]]
        self._bm25 = BM25Okapi(corpus)
        self._doc_meta = {d.id: (d.title, d.uri) for d in store.all_documents()}

    def retrieve(self, *, query: str, query_embedding: list[float],
                 top_k: int) -> list[RetrievedChunk]:
        if not self._chunks:
            return []
        q_tokens = _tok(query)
        q_set = set(q_tokens)
        scores = self._bm25.get_scores(q_tokens)
        order = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:top_k]
        kept = [i for i in order if q_set & set(_tok(self._chunks[i].text))]
        if not kept:
            return []
        lo = min(scores[i] for i in kept)
        hi = max(scores[i] for i in kept)
        span = (hi - lo) or 1.0
        out = []
        for i in kept:
            norm = (scores[i] - lo) / span
            # ensure the single best small-corpus hit still reads as relevant
            norm = max(norm, BM25_FLOOR_SCORE) if scores[i] == hi else norm
            c = self._chunks[i]
            title, uri = self._doc_meta.get(c.doc_id, ("", ""))
            out.append(RetrievedChunk(chunk=c, score=norm, doc_title=title, doc_uri=uri))
        return out
