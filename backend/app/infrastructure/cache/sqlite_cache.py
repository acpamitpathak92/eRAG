"""SQLite-backed semantic cache (no Redis).

Correctness guard: entries are keyed by a coarse *scope* signature in addition
to embedding similarity, so surface-similar questions with different intent
don't collide. A hit requires same scope AND cosine >= threshold. TTL evicts
stale entries; invalidate_all() is called whenever knowledge changes.
"""
from __future__ import annotations

import json
import math
import sqlite3
import time
from pathlib import Path


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


class SQLiteSemanticCache:
    def __init__(self, path: str, similarity_threshold: float, ttl_seconds: int) -> None:
        self.threshold = similarity_threshold
        self.ttl = ttl_seconds
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.execute(
            """CREATE TABLE IF NOT EXISTS cache(
                 id INTEGER PRIMARY KEY AUTOINCREMENT,
                 question TEXT, scope TEXT, embedding TEXT,
                 answer TEXT, payload TEXT, created_at REAL)"""
        )
        self._conn.commit()

    def lookup(self, embedding: list[float], scope: str) -> dict | None:
        now = time.time()
        cur = self._conn.execute(
            "SELECT embedding, answer, payload, created_at FROM cache WHERE scope=?",
            (scope,),
        )
        best, best_sim = None, 0.0
        for emb_s, answer, payload_s, created in cur.fetchall():
            if now - created > self.ttl:
                continue
            sim = _cosine(embedding, json.loads(emb_s))
            if sim >= self.threshold and sim > best_sim:
                best_sim = sim
                best = {"answer": answer, "payload": json.loads(payload_s), "similarity": sim}
        return best

    def store(self, *, question: str, embedding: list[float], scope: str,
              answer: str, payload: dict) -> None:
        self._conn.execute(
            "INSERT INTO cache(question,scope,embedding,answer,payload,created_at)"
            " VALUES(?,?,?,?,?,?)",
            (question, scope, json.dumps(embedding), answer, json.dumps(payload), time.time()),
        )
        self._conn.commit()

    def invalidate_all(self) -> None:
        self._conn.execute("DELETE FROM cache")
        self._conn.commit()
