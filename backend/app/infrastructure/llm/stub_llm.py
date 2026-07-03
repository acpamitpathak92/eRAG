"""Offline LLM provider: extractive, grounded, deterministic.

Returns the most on-topic *content line* from the retrieved passages, verbatim,
with a citation marker. Because it only emits text drawn from context, it cannot
hallucinate — useful as a baseline and for offline CI.

Limitations are by design: it selects a single line and cannot synthesize across
chunks (so table/list answers that require reasoning are out of reach). That is
the job of a real provider (Qwen/Gemini/Groq).
"""
from __future__ import annotations

import re

from app.constants import INSUFFICIENT_CONTEXT, MIN_LINE_WORDS, MIN_WORD_LEN, TOKEN_PATTERN

_HEADING     = re.compile(r"^\s{0,3}#{1,6}\s")
_MARKUP_ONLY = re.compile(r"^[\s*\-_=|>#`.]+$")


def _fold(token: str) -> str:
    """Crude singular fold so plural/singular forms match (chatbots → chatbot)."""
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def _terms(text: str) -> set[str]:
    return {_fold(w) for w in TOKEN_PATTERN.findall(text.lower()) if len(w) >= MIN_WORD_LEN}


def _clean_line(line: str) -> str:
    line = re.sub(r"^[\s*\-+>|#`]+", "", line).strip(" |").strip()
    return re.sub(r"\s{2,}", " ", line)


class StubLLM:
    def generate(self, *, system: str, prompt: str, temperature: float) -> str:
        q = ""
        if "QUESTION:" in prompt:
            q = prompt.split("QUESTION:", 1)[1].split("\n", 1)[0].strip()
        ctx = prompt.split("CONTEXT:", 1)[-1].split("QUESTION:", 1)[0]
        q_terms = _terms(q)
        if not q_terms:
            return INSUFFICIENT_CONTEXT

        best, best_overlap, best_marker = "", 0, ""
        for block in ctx.split("\n\n"):
            block = block.strip()
            if not block:
                continue
            marker = block.split("]", 1)[0] + "]" if block.startswith("[") else ""
            body = block.split("]", 1)[-1]
            for raw_line in body.splitlines():
                if _HEADING.match(raw_line) or _MARKUP_ONLY.match(raw_line):
                    continue
                line = _clean_line(raw_line)
                if len(line.split()) < MIN_LINE_WORDS:
                    continue
                overlap = len(q_terms & _terms(line))
                if overlap > best_overlap:
                    best, best_overlap, best_marker = line, overlap, marker

        if not best or best_overlap == 0:
            return INSUFFICIENT_CONTEXT
        return f"{best} {best_marker}".strip()
