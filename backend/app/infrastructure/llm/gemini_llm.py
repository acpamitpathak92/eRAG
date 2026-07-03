"""Gemini provider (e.g. gemini-2.5-flash) via the Generative Language REST API.

Dependency-free (stdlib urllib), matching QwenLLM. The grounded SYSTEM_PROMPT is
passed as systemInstruction so the model stays on-context; temperature defaults
to 0 for deterministic, faithful answers. The API key is injected by the
container from the environment and never logged.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request

from app.constants import ERROR_DETAIL_MAX_CHARS, INSUFFICIENT_CONTEXT


class GeminiLLM:
    def __init__(self, *, api_key: str, model: str, base_url: str,
                 timeout_seconds: int = 60, max_output_tokens: int = 1024) -> None:
        if not api_key:
            raise ValueError("Gemini API key is required (set GEMINI_API_KEY).")
        self._api_key = api_key
        self._model = model
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds
        self._max_tokens = max_output_tokens

    def generate(self, *, system: str, prompt: str, temperature: float) -> str:
        url = f"{self._base_url}/models/{self._model}:generateContent"
        body = json.dumps({
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": self._max_tokens,
            },
        }).encode()
        req = urllib.request.Request(
            url, data=body,
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": self._api_key,  # key in header, not the URL
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                data = json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "ignore")[:ERROR_DETAIL_MAX_CHARS]
            raise RuntimeError(f"Gemini HTTP {exc.code}: {detail}") from exc
        return self._extract_text(data)

    @staticmethod
    def _extract_text(data: dict) -> str:
        candidates = data.get("candidates") or []
        if not candidates:
            return INSUFFICIENT_CONTEXT
        parts = candidates[0].get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts).strip()
        return text or INSUFFICIENT_CONTEXT
