"""Composition root / dependency-injection container.

This is the *only* module that names concrete implementations. Everything else
depends on ports. Swapping SQLite->Redis or Stub->Qwen happens here, driven by
config — no business-logic file changes.
"""
from __future__ import annotations

import logging
import os
from functools import lru_cache

from app.application.ingestion import IngestionService
from app.application.pipeline import QueryPipeline
from app.config import Settings, load_settings
from app.domain.ports import IRetriever
from app.infrastructure.cache.sqlite_cache import SQLiteSemanticCache
from app.infrastructure.connectors.gitlab_connector import GitLabWikiConnector
from app.infrastructure.connectors.pdf_connector import PdfConnector
from app.infrastructure.connectors.sharepoint_connector import SharePointConnector
from app.infrastructure.connectors.text_connectors import (
    JsonConnector,
    MarkdownConnector,
    TxtConnector,
)
from app.infrastructure.connectors.url_connector import UrlConnector
from app.infrastructure.embeddings.hash_embedder import HashEmbedder
from app.infrastructure.llm.aiaas_llm import AiaaLLM
from app.infrastructure.llm.gemini_llm import GeminiLLM
from app.infrastructure.llm.groq_llm import GroqLLM
from app.infrastructure.llm.qwen_llm import QwenLLM
from app.infrastructure.llm.stub_llm import StubLLM
from app.infrastructure.retrieval.bm25_retriever import BM25Retriever
from app.infrastructure.retrieval.hybrid_retriever import HybridRetriever
from app.infrastructure.retrieval.lexical_reranker import LexicalReranker
from app.infrastructure.retrieval.vector_retriever import VectorRetriever
from app.infrastructure.store.file_store import FileKnowledgeStore

log = logging.getLogger("ekip")

# No-arg connectors only; sharepoint/gitlab_wiki need settings + secrets and
# are built explicitly in _build_connectors.
_CONNECTOR_REGISTRY = {
    "markdown": MarkdownConnector,
    "txt":      TxtConnector,
    "json":     JsonConnector,
    "pdf":      PdfConnector,
    "url":      UrlConnector,   # catch-all — must stay last in connectors.enabled
}


class Container:
    """Holds singletons built from Settings. Cheap to construct, lives per-process."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.embedder = self._build_embedder()
        self.store = FileKnowledgeStore(settings.store.root)
        self.cache = self._build_cache()
        self.reranker = LexicalReranker(
            score_weight=settings.retrieval.rerank_score_weight,
            coverage_weight=settings.retrieval.rerank_coverage_weight,
        )
        self.llm = self._build_llm()
        self.connectors = self._build_connectors()
        self.ingestion = IngestionService(
            settings=settings, connectors=self.connectors, embedder=self.embedder,
            store=self.store, cache=self.cache,
        )

    # ---- factories ---------------------------------------------------------
    def _build_embedder(self):
        if self.settings.embeddings.provider == "hash":
            return HashEmbedder(dim=self.settings.embeddings.dim)
        raise NotImplementedError("Configure 'hash'; sentence_transformers provider TBD.")

    def _build_cache(self):
        c = self.settings.cache
        if c.provider == "sqlite":
            return SQLiteSemanticCache(c.path, c.similarity_threshold, c.ttl_seconds)
        raise NotImplementedError("Configure 'sqlite'; redis provider TBD.")

    def _build_llm(self):
        # providers list takes priority; falls back to the single provider field
        # for backwards compatibility.  "stub" is always the last resort.
        providers = self.settings.llm.providers or [self.settings.llm.provider]
        if "stub" not in providers:
            providers = list(providers) + ["stub"]

        for provider in providers:
            try:
                llm = self._init_provider(provider)
                if llm is not None:
                    if provider != "stub":
                        log.info("LLM provider active: %s (%s)", provider, type(llm).__name__)
                    return llm
            except Exception as exc:
                log.warning("Provider '%s' failed (%s); trying next.", provider, exc)

        return StubLLM()

    def _init_provider(self, provider: str):
        """Try to build one concrete LLM. Returns instance or raises on failure."""
        if provider == "aiaas":
            a = self.settings.aiaas
            return AiaaLLM(
                broker_url=a.broker_url,
                gateway_url=a.gateway_url,
                model=a.model,
                auth_mode=a.auth_mode,
                timeout_seconds=a.timeout_seconds,
                max_output_tokens=a.max_output_tokens,
                verify_ssl=a.verify_ssl,
            )
        if provider == "gemini":
            g = self.settings.gemini
            return GeminiLLM(
                api_key=os.environ.get("GEMINI_API_KEY", ""),
                model=g.model, base_url=g.base_url,
                timeout_seconds=g.timeout_seconds,
                max_output_tokens=g.max_output_tokens,
            )
        if provider == "groq":
            g = self.settings.groq
            return GroqLLM(
                api_key=os.environ.get("GROQ_API_KEY", ""),
                model=g.model, base_url=g.base_url,
                timeout_seconds=g.timeout_seconds,
                max_output_tokens=g.max_output_tokens,
            )
        if provider == "qwen":
            return QwenLLM(
                self.settings.llm.model,
                self.settings.llm.base_url,
                self.settings.llm.timeout_seconds,
            )
        if provider == "stub":
            return StubLLM()
        log.warning("Unknown provider '%s'; skipping.", provider)
        return None

    def _build_connectors(self):
        connectors = []
        for name in self.settings.connectors.enabled:
            if name == "sharepoint":
                connectors.append(SharePointConnector(
                    tenant_id=self.settings.sharepoint.tenant_id,
                    client_id=self.settings.sharepoint.client_id,
                    client_secret=os.environ.get("SHAREPOINT_CLIENT_SECRET", ""),
                ))
            elif name == "gitlab_wiki":
                connectors.append(GitLabWikiConnector(
                    base_url=self.settings.gitlab.base_url,
                    token=os.environ.get("GITLAB_TOKEN", ""),
                ))
            elif name in _CONNECTOR_REGISTRY:
                connectors.append(_CONNECTOR_REGISTRY[name]())
        return connectors

    def retriever_factory(self) -> IRetriever:
        """Fresh retriever reflecting current corpus, per the configured strategy."""
        strat = self.settings.retrieval.strategy
        if strat == "bm25":
            return BM25Retriever(self.store)
        if strat == "vector":
            return VectorRetriever(self.store)
        return HybridRetriever(
            BM25Retriever(self.store), VectorRetriever(self.store),
            self.settings.retrieval.bm25_weight, self.settings.retrieval.vector_weight,
        )

    def pipeline(self) -> QueryPipeline:
        return QueryPipeline(
            settings=self.settings, embedder=self.embedder,
            retriever_factory=self.retriever_factory, reranker=self.reranker,
            llm=self.llm, cache=self.cache,
        )


@lru_cache
def get_container() -> Container:
    return Container(load_settings())
