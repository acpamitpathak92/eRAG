"""Query pipeline orchestrator — the spine of the platform.

Implements the spec pipeline exactly, as explicit, testable stages:

    understand -> normalize -> cache lookup -> ambiguity gate
    -> retrieve (single or multi-query) -> rerank
    -> CRAG support eval -> (rewrite + retry, capped) -> generate (grounded)
    -> confidence gate -> cache store

Query understanding happens first: intent is classified, key entities are
extracted, the query is expanded with synonyms for better BM25 recall, and
compound questions are split so retrieval covers each part independently.
The retriever is built once per answer() call and reused across the CRAG
retry loop — no redundant index rebuilds within a single request.

Anti-hallucination is enforced structurally: generation only ever sees
retrieved passages, INSUFFICIENT_CONTEXT and the confidence gate both route
to abstention, and the refusal text is configurable.
"""
from __future__ import annotations

import logging
import time
from typing import Callable

log = logging.getLogger("ekip.pipeline")

from app.application.query_corrector import QueryCorrector
from app.application.query_understanding import QueryUnderstanding
from app.config import Settings
from app.constants import (
    CITATION_PATTERN,
    INSUFFICIENT_CONTEXT,
    MAX_SCOPE_TERMS,
    MIN_CONTENT_WORDS,
    MIN_WORD_LEN,
    STOP_WORDS_PIPELINE,
    TOKEN_PATTERN,
    WHITESPACE_PATTERN,
)

# Demonstrative/referential pronouns that make a question depend on prior context.
# Already in STOP_WORDS_PIPELINE (so excluded from content-word count), but we
# need to detect their presence separately to catch dangling-reference questions.
_REFERENTIAL: frozenset[str] = frozenset({"this", "that", "these", "those", "it"})

# Quantifier/existential words that survive STOP_WORDS_PIPELINE but carry no
# retrieval signal on their own (e.g. "there", "any" in "Is there any code...").
_WEAK_FILLER: frozenset[str] = frozenset({
    "there", "any", "some", "few", "many", "much", "all", "more", "less", "most",
})
from app.domain.models import Answer, Citation, Query, QueryAnalysis, RetrievedChunk
from app.domain.ports import (
    IEmbeddingProvider,
    ILLMProvider,
    IReranker,
    IRetriever,
    ISemanticCache,
)
from app.infrastructure.llm.grounded import SYSTEM_PROMPT, build_prompt


class QueryPipeline:
    def __init__(
        self,
        *,
        settings: Settings,
        embedder: IEmbeddingProvider,
        retriever_factory: Callable[[], IRetriever],
        reranker: IReranker,
        llm: ILLMProvider,
        cache: ISemanticCache,
    ) -> None:
        self._s = settings
        self._embedder = embedder
        self._retriever_factory = retriever_factory
        self._reranker = reranker
        self._llm = llm
        self._cache = cache
        self._understander = QueryUnderstanding()
        self._corrector    = QueryCorrector(llm)

    # ---- public entrypoint -------------------------------------------------

    def answer(self, raw_query: str) -> Answer:
        t0 = time.perf_counter()
        timings: dict[str, float] = {}

        # 0a. correct typos / grammar before anything else
        tc = time.perf_counter()
        corrected = self._corrector.correct(raw_query)
        timings["correction_ms"] = _ms(tc)
        was_corrected = QueryCorrector.was_corrected(raw_query, corrected)
        # Use the corrected form for all downstream processing;
        # the original is preserved in Answer.corrected_query so the UI
        # can show "Interpreted as: <corrected>" when a fix was made.
        effective_raw = corrected if was_corrected else raw_query

        # 0b. understand the query — classify intent, extract entities, expand
        # Pass effective_raw (pre-normalization) so the understander can detect
        # newline-separated topic lists before _normalize collapses \n → space.
        q = Query(raw=effective_raw, normalized=self._normalize(effective_raw))
        analysis = self._understander.analyze(q.normalized, raw=effective_raw)
        q_emb = self._embedder.embed([q.normalized])[0]
        scope = self._scope(q.normalized)

        # 1. semantic cache (keyed on original query, not expanded form)
        ts = time.perf_counter()
        hit = self._cache.lookup(q_emb, scope)
        timings["cache_ms"] = _ms(ts)
        if hit:
            return self._from_cache(q, hit, timings, t0, analysis,
                                    corrected_query=corrected if was_corrected else "")

        # 2. ambiguity gate
        amb = self._ambiguity(q.normalized)
        if amb:
            return Answer(
                query_id=q.id, text="", confidence=0.0,
                clarification_needed=True, clarification_questions=amb,
                question_type=analysis.question_type,
                key_entities=analysis.key_entities,
                corrected_query=corrected if was_corrected else "",
                timings_ms=_finalize(timings, t0),
            )

        # 3-5. build retriever once, retrieve → rerank → CRAG
        # For multi-topic questions both rerank_top_n and top_k scale up so
        # every topic has chunks reaching the LLM. top_k is always ≥ top_n+2
        # so the reranker has candidates to choose from.
        retriever = self._retriever_factory()
        effective_top_n = self._s.retrieval.rerank_top_n + analysis.extra_chunks
        effective_top_k = max(self._s.retrieval.top_k, effective_top_n + 2)
        retrieved, support = self._retrieve_rerank(
            analysis.expanded_query, q_emb, timings, retriever,
            sub_queries=analysis.sub_queries,
            rerank_top_n=effective_top_n,
            top_k=effective_top_k,
        )
        rewrites = 0
        query_used = analysis.expanded_query
        while support < self._s.crag.min_support_score and rewrites < self._s.crag.max_rewrites:
            rewrites += 1
            query_used = self._rewrite(query_used)
            rq_emb = self._embedder.embed([query_used])[0]
            retrieved, support = self._retrieve_rerank(
                query_used, rq_emb, timings, retriever,
                rerank_top_n=effective_top_n,
                top_k=effective_top_k,
            )
        timings["rewrites"] = rewrites

        # 6. abstain if unsupported or not grounded (anti-hallucination)
        # For multi-topic queries check groundedness against each sub-query and
        # take the best: a chunk covering any one of the topics is genuinely
        # relevant — it doesn't need to cover all topics simultaneously.
        grounded = self._groundedness(
            q.normalized, retrieved,
            sub_queries=analysis.sub_queries or None,
        )
        if (not retrieved or support < self._s.crag.abstain_score
                or grounded < self._s.crag.min_groundedness):
            return self._abstain(q, retrieved, timings, t0, analysis,
                                 corrected_query=corrected if was_corrected else "")

        # 7. grounded generation — inject format hint so the LLM structures
        #    its answer to match what the user actually asked for
        tg = time.perf_counter()
        passages = [rc.chunk.text for rc in retrieved]
        prompt = build_prompt(q.raw, passages, answer_hint=analysis.answer_hint)
        text = self._llm.generate(
            system=SYSTEM_PROMPT, prompt=prompt, temperature=self._s.llm.temperature
        )
        timings["llm_ms"] = _ms(tg)

        if INSUFFICIENT_CONTEXT in text.upper():
            return self._abstain(q, retrieved, timings, t0, analysis,
                                 corrected_query=corrected if was_corrected else "")

        # 8. confidence gate
        confidence = round(min(max(support, 0.0), 1.0), 3)
        if confidence < self._s.answer.min_confidence:
            return self._abstain(q, retrieved, timings, t0, analysis,
                                 corrected_query=corrected if was_corrected else "")

        # 9. citations
        cited = self._parse_citations(text, retrieved)
        answer = Answer(
            query_id=q.id, text=text, confidence=confidence,
            citations=cited, retrieved=retrieved,
            question_type=analysis.question_type,
            key_entities=analysis.key_entities,
            corrected_query=corrected if was_corrected else "",
            timings_ms=_finalize(timings, t0),
        )

        # 10. cache the grounded answer
        self._cache.store(
            question=q.normalized, embedding=q_emb, scope=scope, answer=text,
            payload={
                "confidence": confidence,
                "citations": [c.model_dump() for c in cited],
                "question_type": analysis.question_type,
                "key_entities": analysis.key_entities,
            },
        )
        return answer

    # ---- stages ------------------------------------------------------------

    def _retrieve_rerank(
        self,
        query: str,
        q_emb: list[float],
        timings: dict,
        retriever: IRetriever,
        sub_queries: list[str] | None = None,
        rerank_top_n: int | None = None,
        top_k: int | None = None,
    ) -> tuple[list[RetrievedChunk], float]:
        tr = time.perf_counter()

        top_n = rerank_top_n if rerank_top_n is not None else self._s.retrieval.rerank_top_n
        fetch_k = top_k if top_k is not None else self._s.retrieval.top_k

        if sub_queries:
            # Multi-topic: retrieve AND rerank each sub-query against its own
            # query string so coverage is scored per-topic, not against the full
            # combined query (which would dilute scores to near zero).
            merged: dict[str, RetrievedChunk] = {}
            per_q = max(fetch_k // len(sub_queries) + 2, 4)
            for sq in sub_queries:
                sq_emb = self._embedder.embed([sq])[0]
                sq_cands = retriever.retrieve(
                    query=sq, query_embedding=sq_emb, top_k=per_q
                )
                sq_ranked = self._reranker.rerank(
                    query=sq, candidates=sq_cands, top_n=per_q
                )
                for rc in sq_ranked:
                    if rc.chunk.id not in merged or rc.score > merged[rc.chunk.id].score:
                        merged[rc.chunk.id] = rc
            ranked = sorted(merged.values(), key=lambda r: r.score, reverse=True)[:top_n]
        else:
            cands = retriever.retrieve(
                query=query, query_embedding=q_emb, top_k=fetch_k
            )
            ranked = self._reranker.rerank(
                query=query, candidates=cands, top_n=top_n
            )

        timings["retrieval_ms"] = _ms(tr)
        support = ranked[0].score if ranked else 0.0
        _log_chunks(query, ranked)
        return ranked, support

    @staticmethod
    def _normalize(text: str) -> str:
        return WHITESPACE_PATTERN.sub(" ", text).strip().lower()

    @staticmethod
    def _scope(normalized: str) -> str:
        """Coarse intent signature so different-intent lookalikes don't collide."""
        terms = sorted({
            w for w in TOKEN_PATTERN.findall(normalized)
            if w not in STOP_WORDS_PIPELINE and len(w) >= MIN_WORD_LEN
        })
        return " ".join(terms[:MAX_SCOPE_TERMS])

    def _ambiguity(self, normalized: str) -> list[str]:
        words = TOKEN_PATTERN.findall(normalized)
        content = [
            w for w in words
            if w not in STOP_WORDS_PIPELINE and len(w) >= MIN_WORD_LEN
        ]
        if len(content) < MIN_CONTENT_WORDS:
            return ["Could you add more detail? Your question is too short to retrieve "
                    "reliable knowledge — what specifically would you like to know?"]

        # Catch referentially ambiguous questions like "Is there any code to support this?"
        # "this/that/it/these/those" are stop words so they don't appear in `content`,
        # but their presence means the question depends on prior context to be answerable.
        # Strip out weak filler ("there", "any", …) to see if any real subject remains.
        if any(w in _REFERENTIAL for w in words):
            substantive = [w for w in content if w not in _WEAK_FILLER]
            if len(substantive) < MIN_CONTENT_WORDS + 1:
                return [
                    "Your question refers to 'this' or 'it' without saying what you mean. "
                    "Could you be more specific about what you'd like to know?"
                ]
        return []

    @staticmethod
    def _rewrite(query: str) -> str:
        """Deterministic offline rewrite: distill to a keyword query.

        Changes the BM25 surface enough to recover from a weak first pass
        without a network call. With a real LLM configured this can be
        swapped for an LLM rewrite that preserves intent more faithfully.
        """
        terms = [
            w for w in TOKEN_PATTERN.findall(query.lower())
            if w not in STOP_WORDS_PIPELINE and len(w) >= MIN_WORD_LEN
        ]
        return " ".join(terms) or query

    @staticmethod
    def _groundedness(
        normalized: str,
        retrieved: list[RetrievedChunk],
        sub_queries: list[str] | None = None,
    ) -> float:
        """Fraction of meaningful query terms present in the top retrieved chunk.

        For single-topic queries: score against the full normalized query.
        For multi-topic queries: score against each sub-query independently and
        return the best — a chunk covering any one topic is genuinely grounded.
        """
        if not retrieved:
            return 0.0
        top_terms = set(TOKEN_PATTERN.findall(retrieved[0].chunk.text.lower()))
        queries = sub_queries if sub_queries else [normalized]
        best = 0.0
        for q in queries:
            q_terms = {
                w for w in TOKEN_PATTERN.findall(q.lower())
                if w not in STOP_WORDS_PIPELINE and len(w) >= MIN_WORD_LEN
            }
            if not q_terms:
                continue
            score = len(q_terms & top_terms) / len(q_terms)
            if score > best:
                best = score
        return best

    @staticmethod
    def _parse_citations(text: str, retrieved: list[RetrievedChunk]) -> list[Citation]:
        """Map [n] markers in the answer back to the passages they reference."""
        idxs = {int(m) for m in CITATION_PATTERN.findall(text)}
        chosen = [retrieved[i - 1] for i in sorted(idxs) if 1 <= i <= len(retrieved)]
        if not chosen:
            chosen = retrieved[:1]
        return [Citation(doc_title=rc.doc_title, doc_uri=rc.doc_uri, chunk_id=rc.chunk.id)
                for rc in chosen]

    def _from_cache(self, q: Query, hit: dict, timings: dict, t0: float,
                    analysis: QueryAnalysis, corrected_query: str = "") -> Answer:
        payload = hit.get("payload", {})
        cits = [Citation(**c) for c in payload.get("citations", [])]
        return Answer(
            query_id=q.id, text=hit["answer"],
            confidence=payload.get("confidence", 0.0), citations=cits,
            cache_hit=True,
            question_type=payload.get("question_type", analysis.question_type),
            key_entities=payload.get("key_entities", analysis.key_entities),
            corrected_query=corrected_query,
            timings_ms=_finalize(timings, t0),
        )

    def _abstain(self, q: Query, retrieved: list[RetrievedChunk], timings: dict,
                 t0: float, analysis: QueryAnalysis, corrected_query: str = "") -> Answer:
        return Answer(
            query_id=q.id, text=self._s.answer.refusal_text, confidence=0.0,
            abstained=True, retrieved=retrieved or [],
            question_type=analysis.question_type,
            key_entities=analysis.key_entities,
            corrected_query=corrected_query,
            timings_ms=_finalize(timings, t0),
        )


_DIAGNOSTIC_TOPICS: list[tuple[str, list[str]]] = [
    ("HTTP 429 / rate-limit",  ["429", "rate limit", "rate_limit", "throttle", "quota"]),
    ("JSON schema/validation", ["json", "schema", "validation", "malformed"]),
    ("temperature",            ["temperature", "nondeterministic", "deterministic"]),
    ("context caching",        ["context caching", "caching", "cache"]),
    ("version pinning",        ["version pinning", "pinning", "version"]),
]


def _log_chunks(query: str, chunks: list[RetrievedChunk]) -> None:
    if not chunks:
        log.debug("Retrieved 0 chunks for query: %r", query)
        return

    log.debug("Retrieved %d chunks for query: %r", len(chunks), query)
    for i, rc in enumerate(chunks, 1):
        snippet = rc.chunk.text[:200].replace("\n", " ")
        log.debug(
            "  [%d] score=%.4f  doc=%r  chunk_id=%s\n      %s…",
            i, rc.score, rc.doc_title, rc.chunk.id, snippet,
        )

    combined = " ".join(rc.chunk.text.lower() for rc in chunks)
    hits, misses = [], []
    for label, keywords in _DIAGNOSTIC_TOPICS:
        if any(kw in combined for kw in keywords):
            hits.append(label)
        else:
            misses.append(label)
    if hits:
        log.info("Retrieval COVERED  topics: %s", " | ".join(hits))
    if misses:
        log.warning("Retrieval MISSING  topics: %s", " | ".join(misses))


def _ms(since: float) -> float:
    return round((time.perf_counter() - since) * 1000, 2)


def _finalize(timings: dict, t0: float) -> dict:
    timings["total_ms"] = round((time.perf_counter() - t0) * 1000, 2)
    return timings
