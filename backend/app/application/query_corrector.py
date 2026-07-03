"""Query correction: fix typos and grammar before retrieval.

Uses the configured LLM with a tight, focused prompt so the LLM only fixes
mistakes without altering intent or domain vocabulary. Falls back to the
original query on any failure or when StubLLM is active (it can't follow
instructions for correction).

Design notes:
- temperature=0.0 → deterministic correction, not creative rewriting
- max_output_tokens is kept small; the corrected query should be ≤ the input length
- The system prompt explicitly forbids touching technical terms so "Gemini",
  "SharePoint", "BM25", etc. are never "corrected" to something else
"""
from __future__ import annotations

import logging
import re

from app.domain.ports import ILLMProvider

log = logging.getLogger("ekip")

_CORRECTION_SYSTEM = (
    "You are a text correction assistant. Your ONLY task is to fix spelling "
    "mistakes and grammatical errors in the user's question.\n\n"
    "Rules:\n"
    "- Do NOT change the meaning or intent of the question.\n"
    "- Do NOT add information not present in the original.\n"
    "- Do NOT correct or alter technical terms, product names, acronyms, or "
    "domain vocabulary — treat them as intentionally spelled (e.g. 'Gemini', "
    "'SharePoint', 'BM25', 'API', 'LLM', 'PDF', 'RAG', 'JSON' are all correct).\n"
    "- Return ONLY the corrected question — no explanation, no prefix, no quotes.\n"
    "- If there are no errors, return the question exactly as given.\n"
    "- If the correction is longer than 1.5× the original, return the original."
)

_CORRECTION_PROMPT = "Correct this question (fix only typos and grammar):\n{question}"

# If the LLM returns this, it means correction is not supported (StubLLM path)
_UNSUPPORTED = "CORRECTION_UNSUPPORTED"

# Reasonable length guard: reject correction if it's suspiciously longer
_MAX_LENGTH_RATIO = 1.5


class QueryCorrector:
    """Correct typos and grammar in a user query using the configured LLM."""

    def __init__(self, llm: ILLMProvider) -> None:
        self._llm = llm
        # StubLLM is extractive — it can't paraphrase or correct grammar.
        # Detect it by class name to avoid importing the concrete class here
        # (which would create an infrastructure dependency in application layer).
        self._enabled = type(llm).__name__ != "StubLLM"

    def correct(self, raw_query: str) -> str:
        """Return a corrected version of the query, or the original if nothing changed."""
        if not self._enabled:
            return raw_query

        if len(raw_query.split()) < 3:
            # Very short queries — too risky to alter; correction often over-reaches
            return raw_query

        try:
            corrected = self._llm.generate(
                system=_CORRECTION_SYSTEM,
                prompt=_CORRECTION_PROMPT.format(question=raw_query),
                temperature=0.0,
            )
        except Exception as exc:
            log.warning("Query correction failed (%s); using original.", exc)
            return raw_query

        corrected = corrected.strip().strip('"').strip("'")

        # Safety checks — reject the corrected form if it looks wrong
        if not corrected or corrected == _UNSUPPORTED:
            return raw_query
        if corrected.upper().startswith("INSUFFICIENT"):
            return raw_query
        if len(corrected) > len(raw_query) * _MAX_LENGTH_RATIO:
            # LLM added content — reject
            log.warning("Correction too long (%.1f×); using original.", len(corrected)/len(raw_query))
            return raw_query

        return corrected

    @staticmethod
    def was_corrected(original: str, corrected: str) -> bool:
        """True if the corrected form differs meaningfully from the original."""
        return original.strip().lower() != corrected.strip().lower()
