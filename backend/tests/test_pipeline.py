"""Behavioural contract for the query pipeline — the anti-hallucination spine.

These tests pin the four routing outcomes that matter:
grounded answer, cache hit, clarification, and abstention.
"""
import os
from pathlib import Path

import pytest

os.environ.setdefault("EKIP_CONFIG_PATH", str(Path(__file__).parents[2] / "config" / "config.yaml"))

from app.container import Container          # noqa: E402
from app.config import load_settings         # noqa: E402


@pytest.fixture()
def container(tmp_path, monkeypatch):
    s = load_settings()
    s.store.root = str(tmp_path / "knowledge")
    s.cache.path = str(tmp_path / "cache.db")
    c = Container(s)
    kp = tmp_path / "leave.md"
    kp.write_text(
        "# Annual Leave Policy\n\nFull-time employees accrue 24 days of paid "
        "annual leave per calendar year.\n", encoding="utf-8",
    )
    c.ingestion.ingest_uri(str(kp))
    return c


def test_grounded_answer_has_citation(container):
    a = container.pipeline().answer("How many annual leave days do full-time employees get?")
    assert not a.abstained
    assert "24" in a.text
    assert a.citations and a.confidence > 0


def test_cache_hit_on_repeat(container):
    p = container.pipeline()
    q = "How many annual leave days do full-time employees get?"
    p.answer(q)
    assert p.answer(q).cache_hit is True


def test_vague_query_asks_for_clarification(container):
    a = container.pipeline().answer("leave")
    assert a.clarification_needed and a.clarification_questions


def test_out_of_corpus_query_abstains(container):
    a = container.pipeline().answer("What is the policy on cryptocurrency trading bonuses?")
    assert a.abstained and a.confidence == 0.0
