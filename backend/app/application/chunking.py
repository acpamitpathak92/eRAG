"""Semantic-ish chunking: paragraph-aware windows with overlap.

Keeps paragraphs intact where possible, falling back to fixed windows when a
paragraph exceeds chunk_size. Deterministic and dependency-free.
"""
from __future__ import annotations

from app.domain.models import Chunk


def chunk_text(*, doc_id: str, text: str, chunk_size: int, overlap: int) -> list[Chunk]:
    paras = [p.strip() for p in text.split("\n\n") if p.strip()]
    windows: list[str] = []
    buf = ""
    for p in paras:
        if len(p) > chunk_size:
            if buf:
                windows.append(buf); buf = ""
            start = 0
            while start < len(p):
                windows.append(p[start:start + chunk_size])
                start += max(chunk_size - overlap, 1)
        elif len(buf) + len(p) + 2 <= chunk_size:
            buf = f"{buf}\n\n{p}" if buf else p
        else:
            windows.append(buf); buf = p
    if buf:
        windows.append(buf)
    return [Chunk(doc_id=doc_id, ordinal=i, text=w) for i, w in enumerate(windows)]
