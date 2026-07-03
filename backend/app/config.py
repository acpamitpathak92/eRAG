"""Typed configuration loaded from config.yaml with env-var overrides.

Precedence: environment variables (EKIP_*) > config.yaml > field defaults.
This is the *only* place tunables are read. Business logic depends on these
typed models, never on raw dicts or os.environ.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)


class AppCfg(BaseModel):
    name: str = "EKIP"
    environment: str = "local"
    cors_origins: list[str] = Field(default_factory=lambda: ["*"])


class LLMCfg(BaseModel):
    provider: str = "stub"                              # single provider (backwards compat)
    providers: list[str] = Field(default_factory=list)  # ordered fallback list; overrides provider
    model: str = "qwen2.5:7b-instruct"
    temperature: float = 0.0
    base_url: str = "http://localhost:11434"
    timeout_seconds: int = 120                          # used by QwenLLM


class GeminiCfg(BaseModel):
    """Non-secret Gemini params. Lives in config/providers/gemini.yaml.

    The API key is NEVER stored here — it is read from the GEMINI_API_KEY
    environment variable by the container. Generation temperature is shared
    across providers and lives in `llm.temperature`, not here.
    """

    model: str = "gemini-2.5-flash"
    base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    timeout_seconds: int = 60
    max_output_tokens: int = 1024


class GroqCfg(BaseModel):
    """Non-secret Groq params. Lives in config/providers/groq.yaml.

    The API key is NEVER stored here — it is read from GROQ_API_KEY by the
    container. Popular models: llama-3.3-70b-versatile, llama-3.1-8b-instant,
    mixtral-8x7b-32768, gemma2-9b-it.
    """

    model: str = "llama-3.3-70b-versatile"
    base_url: str = "https://api.groq.com/openai/v1"
    timeout_seconds: int = 30
    max_output_tokens: int = 1024


class SharePointCfg(BaseModel):
    """Non-secret SharePoint params. Lives in config/providers/sharepoint.yaml.

    The client secret is NEVER stored here — it is read from
    SHAREPOINT_CLIENT_SECRET by the container.
    """

    tenant_id: str = ""
    client_id: str = ""


class GitLabCfg(BaseModel):
    """Non-secret GitLab params. Lives in config/providers/gitlab.yaml.

    The access token is NEVER stored here — it is read from GITLAB_TOKEN by
    the container.
    """

    base_url: str = "https://gitlab.com"


class EmbeddingsCfg(BaseModel):
    provider: Literal["hash", "sentence_transformers"] = "hash"
    model: str = "BAAI/bge-small-en-v1.5"
    dim: int = 256


class StoreCfg(BaseModel):
    provider: Literal["file", "postgres"] = "file"
    root: str = "./knowledge"


class CacheCfg(BaseModel):
    provider: Literal["sqlite", "redis"] = "sqlite"
    path: str = "./data/semantic_cache.db"
    similarity_threshold: float = 0.92
    ttl_seconds: int = 86_400


class RetrievalCfg(BaseModel):
    strategy: Literal["hybrid", "vector", "bm25"] = "hybrid"
    top_k: int = 15
    rerank_top_n: int = 6
    bm25_weight: float = 0.4           # HybridRetriever: weight on BM25 scores
    vector_weight: float = 0.6         # HybridRetriever: weight on vector scores
    rerank_score_weight: float = 0.5   # LexicalReranker: weight on retrieval score
    rerank_coverage_weight: float = 0.5 # LexicalReranker: weight on term coverage


class ChunkingCfg(BaseModel):
    chunk_size: int = 800
    overlap: int = 120


class CragCfg(BaseModel):
    min_support_score: float = 0.35
    abstain_score: float = 0.20
    min_groundedness: float = 0.30   # top chunk must share this share of query terms
    max_rewrites: int = 1


class AnswerCfg(BaseModel):
    min_confidence: float = 0.35
    refusal_text: str = "I could not find enough trusted knowledge to answer that."


class AiaasCfg(BaseModel):
    """Non-secret AIaaS (UBS) params. Lives in config/providers/aiaas.yaml.

    Auth is obtained at runtime via AzureAuthClient — no secret belongs here.
    auth_mode: DEVPOD | INTERACTIVE | SERVICE_PRINCIPAL
    """

    broker_url: str = ""
    gateway_url: str = ""
    model: str = "Qwen/Qwen3.0-27B"
    auth_mode: str = "DEVPOD"
    timeout_seconds: int = 60
    max_output_tokens: int = 1200
    verify_ssl: bool = False


class ConnectorsCfg(BaseModel):
    enabled: list[str] = Field(default_factory=lambda: ["markdown", "txt", "json"])


class LoggingCfg(BaseModel):
    level: str = "INFO"
    dir: str = "./logs"


_MERGED_YAML: dict = {}


class _YamlSource(PydanticBaseSettingsSource):
    """Feeds the merged YAML dict as a settings source.

    Placed *below* env in the source ordering so environment variables override
    YAML — the documented precedence (env > YAML > defaults).
    """

    def __init__(self, settings_cls) -> None:
        super().__init__(settings_cls)
        self._data = dict(_MERGED_YAML)

    def get_field_value(self, field, field_name):  # pragma: no cover - unused path
        return self._data.get(field_name), field_name, False

    def __call__(self) -> dict:
        return {k: v for k, v in self._data.items() if v is not None}


class Settings(BaseSettings):
    """Root settings object. Nested env overrides use EKIP_SECTION__FIELD."""

    model_config = SettingsConfigDict(
        env_prefix="EKIP_", env_nested_delimiter="__", extra="ignore"
    )

    app: AppCfg = AppCfg()
    llm: LLMCfg = LLMCfg()
    gemini: GeminiCfg = GeminiCfg()
    groq: GroqCfg = GroqCfg()
    aiaas: AiaasCfg = AiaasCfg()
    sharepoint: SharePointCfg = SharePointCfg()
    gitlab: GitLabCfg = GitLabCfg()
    embeddings: EmbeddingsCfg = EmbeddingsCfg()
    store: StoreCfg = StoreCfg()
    cache: CacheCfg = CacheCfg()
    retrieval: RetrievalCfg = RetrievalCfg()
    chunking: ChunkingCfg = ChunkingCfg()
    crag: CragCfg = CragCfg()
    answer: AnswerCfg = AnswerCfg()
    connectors: ConnectorsCfg = ConnectorsCfg()
    logging: LoggingCfg = LoggingCfg()

    @classmethod
    def settings_customise_sources(
        cls, settings_cls, init_settings, env_settings,
        dotenv_settings, file_secret_settings,
    ):
        # priority: init > env > dotenv > YAML > file secrets
        return (init_settings, env_settings, dotenv_settings,
                _YamlSource(settings_cls), file_secret_settings)


def _find_config(config_path: str | None) -> Path | None:
    """Locate config.yaml robustly, regardless of the launch directory.

    Tries, in order: explicit arg, EKIP_CONFIG_PATH, common cwd-relative spots,
    and finally the canonical location anchored to the source tree.
    """
    candidates: list[Path] = []
    if config_path:
        candidates.append(Path(config_path))
    env = os.environ.get("EKIP_CONFIG_PATH")
    if env:
        candidates.append(Path(env))
    candidates.append(Path("../config/config.yaml"))   # launched from backend/
    candidates.append(Path("config/config.yaml"))      # launched from project root
    # source-anchored fallback: backend/app/config.py -> <root>/config/config.yaml
    candidates.append(Path(__file__).resolve().parents[2] / "config" / "config.yaml")
    for c in candidates:
        if c.is_file():
            return c.resolve()
    return None


def _load_dotenv(project_root: Path) -> None:
    """Load <root>/.env and <root>/backend/.env into the environment.

    Real environment variables always win (setdefault), so .env is a convenience
    layer, not an override. Minimal KEY=VALUE parser — no extra dependency.
    """
    for env_file in (project_root / ".env", project_root / "backend" / ".env"):
        if not env_file.is_file():
            continue
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))


def _anchor_paths(settings: Settings, project_root: Path) -> None:
    """Resolve relative data paths against the project root, not the cwd.

    Without this, `store.root`, `cache.path`, and `logging.dir` resolve against
    whatever directory uvicorn was launched from — so restarting from a different
    folder silently points at a different (empty) store.
    """
    def absolute(value: str) -> str:
        pth = Path(value)
        return str(pth if pth.is_absolute() else (project_root / pth).resolve())

    settings.store.root = absolute(settings.store.root)
    settings.cache.path = absolute(settings.cache.path)
    settings.logging.dir = absolute(settings.logging.dir)


def load_settings(config_path: str | None = None) -> Settings:
    """Load config.yaml + provider files + .env, with env vars overriding YAML.

    Resolution is independent of the working directory: config is discovered via
    _find_config, the project root is its parent's parent, .env is auto-loaded
    from there, and all data paths are anchored to it. Precedence stays
    env > YAML > defaults.
    """
    global _MERGED_YAML
    p = _find_config(config_path)
    project_root = p.parent.parent if p else Path(__file__).resolve().parents[2]

    _load_dotenv(project_root)   # before Settings() so env vars are visible

    raw: dict = {}
    if p:
        raw = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        providers_dir = p.parent / "providers"
        if providers_dir.is_dir():
            for f in sorted(providers_dir.glob("*.yaml")):
                section = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
                raw[f.stem] = {**raw.get(f.stem, {}), **section}

    _MERGED_YAML = raw
    settings = Settings()
    _anchor_paths(settings, project_root)
    return settings
