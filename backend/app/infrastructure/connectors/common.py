"""Shared helpers for connectors normalizing raw sources into KnowledgeDocuments."""
from __future__ import annotations

import hashlib

from app.domain.models import KnowledgeDocument


def clean_text(text: str) -> str:
    lines = [ln.rstrip() for ln in text.replace("\r\n", "\n").split("\n")]
    return "\n".join(lines).strip()


def stable_id(uri: str, suffix: str = "") -> str:
    return hashlib.sha1(f"{uri}{suffix}".encode("utf-8")).hexdigest()


def make_doc(*, source: str, uri: str, title: str, text: str, suffix: str = "") -> KnowledgeDocument:
    doc = KnowledgeDocument(id=stable_id(uri, suffix), source=source, uri=uri,
                            title=title, text=clean_text(text))
    doc.content_hash = doc.compute_hash()
    return doc
