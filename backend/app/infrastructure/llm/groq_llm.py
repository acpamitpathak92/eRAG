"""Groq provider via the Groq REST API (OpenAI-compatible chat completions).

Dependency-free (stdlib urllib), matching GeminiLLM. Groq runs open models
(Llama, Mixtral, Gemma) on custom LPU hardware — fast inference, generous
free tier. The API key is injected by the container from GROQ_API_KEY and
never logged. Non-secret params (model, base_url, timeouts) live in
config/providers/groq.yaml.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request

from app.constants import ERROR_DETAIL_MAX_CHARS, GROQ_USER_AGENT, INSUFFICIENT_CONTEXT


class GroqLLM:
    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        base_url: str,
        timeout_seconds: int = 30,
        max_output_tokens: int = 1024,
    ) -> None:
        if not api_key:
            raise ValueError("Groq API key is required (set GROQ_API_KEY).")
        if not api_key.startswith("gsk_") or len(api_key) > 80 or " " in api_key or "." in api_key:
            raise ValueError(
                f"GROQ_API_KEY looks malformed (len={len(api_key)}, "
                f"starts_with_gsk_={api_key.startswith('gsk_')}). "
                "Copy only the key from console.groq.com — no URLs or extra text."
            )
        self._api_key = api_key
        self._model = model
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds
        self._max_tokens = max_output_tokens

    def generate(self, *, system: str, prompt: str, temperature: float) -> str:
        body = json.dumps({
            "model": self._model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user",   "content": prompt},
            ],
            "temperature": temperature,
            "max_tokens": self._max_tokens,
        }).encode()
        req = urllib.request.Request(
            f"{self._base_url}/chat/completions",
            data=body,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self._api_key}",
                "User-Agent": GROQ_USER_AGENT,
                "Accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                data = json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "ignore")[:ERROR_DETAIL_MAX_CHARS]
            raise RuntimeError(f"Groq HTTP {exc.code}: {detail}") from exc
        try:
            return data["choices"][0]["message"]["content"].strip() or INSUFFICIENT_CONTEXT
        except (KeyError, IndexError):
            return INSUFFICIENT_CONTEXT
