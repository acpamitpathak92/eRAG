"""Qwen provider via an Ollama-compatible local endpoint.

Network-dependent, so it is opt-in (config llm.provider=qwen). The grounded
SYSTEM_PROMPT keeps it on-context. Falls back to raising if the endpoint is
unreachable; the container decides whether to degrade to StubLLM.
"""
from __future__ import annotations

import json
import urllib.request


class QwenLLM:
    def __init__(self, model: str, base_url: str, timeout_seconds: int = 120) -> None:
        self.model = model
        self.base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds

    def generate(self, *, system: str, prompt: str, temperature: float) -> str:
        body = json.dumps({
            "model": self.model,
            "system": system,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": temperature},
        }).encode()
        req = urllib.request.Request(
            f"{self.base_url}/api/generate", data=body,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=self._timeout) as resp:
            data = json.loads(resp.read())
        return (data.get("response") or "").strip()
