"""Simple in-process admin authentication.

Credentials are read from environment variables (set in .env):
  ADMIN_USERNAME  — default: amit
  ADMIN_PASSWORD  — default: amit

Tokens are random 64-char hex strings kept in memory with a 24-hour TTL.
A server restart clears all sessions — by design for this single-process
deployment. For multi-instance, swap the dict for a Redis key-value store
behind the same interface.
"""
from __future__ import annotations

import os
import secrets
import time

from fastapi import Header, HTTPException

_TOKEN_TTL = 86_400          # 24 hours
_tokens: dict[str, float] = {}   # token → expiry unix timestamp


def _env(key: str, default: str) -> str:
    return os.environ.get(key, default)


def verify_credentials(username: str, password: str) -> bool:
    return (
        username == _env("ADMIN_USERNAME", "amit")
        and password == _env("ADMIN_PASSWORD", "amit")
    )


def create_token() -> str:
    token = secrets.token_hex(32)
    _tokens[token] = time.time() + _TOKEN_TTL
    return token


def is_valid(token: str) -> bool:
    expiry = _tokens.get(token)
    if expiry is None:
        return False
    if time.time() > expiry:
        del _tokens[token]
        return False
    return True


def revoke(token: str) -> None:
    _tokens.pop(token, None)


# ── FastAPI dependency ────────────────────────────────────────────────────────

def require_admin(authorization: str = Header(default="")) -> None:
    token = authorization.removeprefix("Bearer ").strip()
    if not is_valid(token):
        raise HTTPException(
            status_code=401,
            detail="Not authorised. Please log in as admin.",
        )
