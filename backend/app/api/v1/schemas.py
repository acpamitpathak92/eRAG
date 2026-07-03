"""Versioned request/response contracts. Stable surface for the frontend."""
from __future__ import annotations

from pydantic import BaseModel, Field

from app.constants import SNIPPET_MAX_CHARS
from app.domain.models import Answer


class LoginRequest(BaseModel):
    username: str = Field(min_length=1)
    password: str = Field(min_length=1)


class ChatRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)


class IngestRequest(BaseModel):
    uri: str = Field(min_length=1)


class ApiResponse(BaseModel):
    ok: bool = True
    data: dict | list | None = None
    error: str | None = None


def answer_to_dict(a: Answer) -> dict:
    """Serialize an Answer for the client.

    Embeddings are internal representation, not part of the API contract: they
    are large, useless to a UI, and shouldn't leak. We return a lean source view
    (title, uri, score, text snippet) instead of the raw retrieved chunks.
    """
    return {
        "query_id": a.query_id,
        "text": a.text,
        "confidence": a.confidence,
        "cache_hit": a.cache_hit,
        "abstained": a.abstained,
        "clarification_needed": a.clarification_needed,
        "clarification_questions": a.clarification_questions,
        "citations": [c.model_dump() for c in a.citations],
        "sources": [
            {
                "doc_title": rc.doc_title,
                "doc_uri": rc.doc_uri,
                "score": rc.score,
                "snippet": rc.chunk.text[:SNIPPET_MAX_CHARS],
            }
            for rc in a.retrieved
        ],
        "question_type": a.question_type,
        "key_entities": a.key_entities,
        "corrected_query": a.corrected_query,
        "timings_ms": a.timings_ms,
    }
