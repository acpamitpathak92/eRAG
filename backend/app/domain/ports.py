"""Ports (interfaces) — defined at *genuine* swap points only.

Deliberately NOT abstracted: logging (stdlib) and configuration
(pydantic-settings). Wrapping those is over-engineering — nobody swaps them,
and an indirection layer would buy nothing but ceremony.

Each port is a structural Protocol, so an implementation conforms by shape;
no inheritance coupling to this module is required.
"""
from __future__ import annotations

from typing import Protocol, runtime_checkable

from app.domain.models import (
    Chunk,
    KnowledgeDocument,
    RetrievedChunk,
)


@runtime_checkable
class ILLMProvider(Protocol):
    def generate(self, *, system: str, prompt: str, temperature: float) -> str: ...


@runtime_checkable
class IEmbeddingProvider(Protocol):
    dim: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...


@runtime_checkable
class IKnowledgeStore(Protocol):
    def upsert(self, doc: KnowledgeDocument) -> None: ...
    def get(self, doc_id: str) -> KnowledgeDocument | None: ...
    def delete(self, doc_id: str) -> None: ...
    def all_chunks(self) -> list[Chunk]: ...
    def all_documents(self) -> list[KnowledgeDocument]: ...


@runtime_checkable
class ISemanticCache(Protocol):
    def lookup(self, embedding: list[float], scope: str) -> dict | None: ...
    def store(self, *, question: str, embedding: list[float], scope: str,
              answer: str, payload: dict) -> None: ...
    def invalidate_all(self) -> None: ...


@runtime_checkable
class IRetriever(Protocol):
    def retrieve(self, *, query: str, query_embedding: list[float],
                 top_k: int) -> list[RetrievedChunk]: ...


@runtime_checkable
class IReranker(Protocol):
    def rerank(self, *, query: str, candidates: list[RetrievedChunk],
               top_n: int) -> list[RetrievedChunk]: ...


@runtime_checkable
class IConnector(Protocol):
    name: str

    def can_handle(self, uri: str) -> bool: ...
    def load(self, uri: str) -> list[KnowledgeDocument]: ...
