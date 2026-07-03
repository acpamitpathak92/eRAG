"""Deterministic, offline embedding provider.

Hashes token n-grams into a fixed-dim vector. No model download, no network.
It is *not* semantically strong, but it lets the whole pipeline boot and be
tested offline. Swap in sentence-transformers/Qwen embeddings via config with
zero changes to business logic (same IEmbeddingProvider shape).
"""
from __future__ import annotations

import hashlib
import math

from app.constants import TOKEN_PATTERN


class HashEmbedder:
    def __init__(self, dim: int = 256) -> None:
        self.dim = dim

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(t) for t in texts]

    def _embed_one(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        for tok in TOKEN_PATTERN.findall(text.lower()):
            h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
            vec[h % self.dim] += 1.0 if (h >> 8) & 1 else -1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]
