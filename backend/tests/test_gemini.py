"""Gemini provider wiring + response parsing (HTTP mocked)."""
import io
import json
import os
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("EKIP_CONFIG_PATH", str(Path(__file__).parents[2] / "config" / "config.yaml"))

from app.config import load_settings              # noqa: E402
from app.container import Container               # noqa: E402
from app.infrastructure.llm.gemini_llm import GeminiLLM  # noqa: E402
from app.infrastructure.llm.stub_llm import StubLLM      # noqa: E402


def test_provider_file_is_merged():
    s = load_settings()
    assert s.gemini.model == "gemini-2.5-flash"
    assert s.gemini.base_url.startswith("https://generativelanguage")


def test_gemini_requires_key():
    try:
        GeminiLLM(api_key="", model="m", base_url="http://x")
        assert False, "should have raised"
    except ValueError:
        pass


def test_gemini_parses_response():
    payload = {"candidates": [{"content": {"parts": [{"text": "Grounded answer [1]"}]}}]}

    class FakeResp(io.BytesIO):
        def __enter__(self): return self
        def __exit__(self, *a): self.close()

    with patch("urllib.request.urlopen", return_value=FakeResp(json.dumps(payload).encode())):
        llm = GeminiLLM(api_key="k", model="gemini-2.5-flash",
                        base_url="https://generativelanguage.googleapis.com/v1beta")
        out = llm.generate(system="sys", prompt="ctx", temperature=0.0)
    assert out == "Grounded answer [1]"


def test_gemini_empty_candidates_means_insufficient():
    assert GeminiLLM._extract_text({"candidates": []}) == "INSUFFICIENT_CONTEXT"


def test_container_selects_gemini_then_falls_back_without_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    s = load_settings()
    s.llm.provider = "gemini"
    c = Container.__new__(Container)          # build just the LLM factory in isolation
    c.settings = s
    # no key -> GeminiLLM raises -> graceful fallback to StubLLM
    assert isinstance(c._build_llm(), StubLLM)


def test_container_builds_gemini_with_key(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    s = load_settings()
    s.llm.provider = "gemini"
    c = Container.__new__(Container)
    c.settings = s
    assert isinstance(c._build_llm(), GeminiLLM)


def test_env_overrides_yaml(monkeypatch):
    # config.yaml has retrieval.strategy: hybrid; env must win.
    monkeypatch.setenv("EKIP_RETRIEVAL__STRATEGY", "bm25")
    s = load_settings()
    assert s.retrieval.strategy == "bm25"


def test_dotenv_autoload_and_cwd_independence(tmp_path, monkeypatch):
    # config discovered from source tree even with no EKIP_CONFIG_PATH and an
    # unrelated cwd; .env values populate the environment.
    monkeypatch.delenv("EKIP_CONFIG_PATH", raising=False)
    monkeypatch.delenv("EKIP_LLM__PROVIDER", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    root = Path(__file__).resolve().parents[2]
    env = root / ".env"
    created = not env.exists()
    if created:
        env.write_text("EKIP_LLM__PROVIDER=gemini\nGEMINI_API_KEY=k-from-dotenv\n")
    try:
        monkeypatch.chdir(tmp_path)            # cwd far from the project
        s = load_settings()
        assert s.llm.provider == "gemini"
        assert os.environ.get("GEMINI_API_KEY") == "k-from-dotenv"
        assert Path(s.store.root).is_absolute()
    finally:
        # _load_dotenv writes into os.environ (by design); undo it so it does
        # not leak into sibling tests.
        os.environ.pop("EKIP_LLM__PROVIDER", None)
        os.environ.pop("GEMINI_API_KEY", None)
        if created:
            env.unlink()
