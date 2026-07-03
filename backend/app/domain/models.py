"""Core domain models. Framework- and storage-agnostic.

These are the nouns the whole system speaks in. Connectors normalize raw
sources *into* KnowledgeDocument; nothing downstream touches raw files.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from enum import Enum
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _uid() -> str:
    return uuid4().hex


class DocStatus(str, Enum):
    DRAFT = "draft"
    PUBLISHED = "published"
    SUPERSEDED = "superseded"


class Chunk(BaseModel):
    id: str = Field(default_factory=_uid)
    doc_id: str
    ordinal: int
    text: str
    embedding: list[float] | None = None
    metadata: dict = Field(default_factory=dict)


class KnowledgeDocument(BaseModel):
    """The single normalized representation of any ingested source."""

    id: str = Field(default_factory=_uid)
    source: str                      # connector name, e.g. "markdown"
    uri: str                         # path or url it came from
    title: str
    text: str                        # cleaned, normalized body
    version: int = 1
    status: DocStatus = DocStatus.PUBLISHED
    content_hash: str = ""
    metadata: dict = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=_now)
    chunks: list[Chunk] = Field(default_factory=list)

    def compute_hash(self) -> str:
        return hashlib.sha256(self.text.encode("utf-8")).hexdigest()


class RetrievedChunk(BaseModel):
    chunk: Chunk
    score: float
    doc_title: str
    doc_uri: str


class Citation(BaseModel):
    doc_title: str
    doc_uri: str
    chunk_id: str


class Query(BaseModel):
    id: str = Field(default_factory=_uid)
    raw: str
    normalized: str = ""


class QueryAnalysis(BaseModel):
    """Result of breaking down what the user actually asked."""
    question_type: str = "unknown"       # factual | procedural | comparative | listing | explanatory | definitional | analytical
    key_entities: list[str] = Field(default_factory=list)   # main topics the user is asking about
    expanded_query: str = ""             # original query + synonym terms for better BM25 recall
    sub_queries: list[str] = Field(default_factory=list)    # non-empty when compound/multi-topic question detected
    answer_hint: str = ""               # format instruction passed to the LLM
    extra_chunks: int = 0               # additional rerank slots needed beyond config default


class Answer(BaseModel):
    query_id: str
    text: str
    confidence: float
    citations: list[Citation] = Field(default_factory=list)
    retrieved: list[RetrievedChunk] = Field(default_factory=list)
    cache_hit: bool = False
    abstained: bool = False
    clarification_needed: bool = False
    clarification_questions: list[str] = Field(default_factory=list)
    question_type: str = "unknown"
    key_entities: list[str] = Field(default_factory=list)
    corrected_query: str = ""   # non-empty only when the query was actually changed
    timings_ms: dict = Field(default_factory=dict)


class KnowledgeUpdateProposal(BaseModel):
    """Knowledge evolution: never overwrite. Propose, version, require approval."""

    id: str = Field(default_factory=_uid)
    target_doc_id: str | None        # None => brand-new document
    proposed_text: str
    rationale: str
    similarity: float
    status: Literal["pending", "approved", "rejected"] = "pending"
    created_at: datetime = Field(default_factory=_now)
