"""UBS AIaaS provider — Azure AD broker auth + OpenAI-compatible gateway.

Auth is handled by AzureAuthClient (aiaas-auth package). The broker performs
the Azure AD OAuth flow externally (DevPod mode) so no browser is required.

The AzureAuthClient is created once (auto_refresh=True keeps it current).
On every generate() call we ask it for the current access token so the
OpenAI client always uses a valid, non-expired credential.

Non-secret params (broker_url, gateway_url, model) live in
config/providers/aiaas.yaml. No secrets are stored in config or code.
"""
from __future__ import annotations

import logging

import httpx
from openai import OpenAI

from aiaas_auth import AuthMode, AzureAuthClient

from app.constants import INSUFFICIENT_CONTEXT

log = logging.getLogger("ekip")


_AUTH_MODES: dict[str, AuthMode] = {
    "DEVPOD":             AuthMode.DEVPOD,
    "INTERACTIVE":        AuthMode.INTERACTIVE,
    "SERVICE_PRINCIPAL":  AuthMode.SERVICE_PRINCIPAL,
}


class AiaaLLM:
    def __init__(
        self,
        *,
        broker_url: str,
        gateway_url: str,
        model: str,
        auth_mode: str = "DEVPOD",
        timeout_seconds: int = 60,
        max_output_tokens: int = 1200,
        verify_ssl: bool = False,
    ) -> None:
        if not broker_url or broker_url == "FIXME":
            raise ValueError(
                "AIaaS broker_url is not set. "
                "Edit config/providers/aiaas.yaml and replace 'FIXME' with your broker URL."
            )
        if not gateway_url:
            raise ValueError("AIaaS gateway_url is required (set in config/providers/aiaas.yaml).")

        mode = _AUTH_MODES.get(auth_mode.upper())
        if mode is None:
            raise ValueError(
                f"Unknown AIaaS auth_mode '{auth_mode}'. "
                f"Valid options: {', '.join(_AUTH_MODES)}"
            )

        self._model = model
        self._max_tokens = max_output_tokens
        self._gateway_url = gateway_url
        self._verify_ssl = verify_ssl

        # Keep the auth client alive — auto_refresh=True means it silently
        # renews the token in the background before it expires.
        self._auth = AzureAuthClient(
            broker_url=broker_url,
            mode=mode,
            auto_refresh=True,
        )
        log.info("AIaaS: auth client ready (mode=%s, model=%s).", auth_mode, model)

    def _get_client(self) -> OpenAI:
        # Called on every request so the OpenAI client always carries the
        # current (possibly refreshed) token. AzureAuthClient.authenticate_broker()
        # returns immediately when the cached token is still valid.
        token = self._auth.authenticate_broker().access_token
        return OpenAI(
            base_url=self._gateway_url,
            api_key=token,
            http_client=httpx.Client(verify=self._verify_ssl),
        )

    def generate(self, *, system: str, prompt: str, temperature: float) -> str:
        try:
            client = self._get_client()
            completion = client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user",   "content": prompt},
                ],
                temperature=temperature,
                max_tokens=self._max_tokens,
            )
            text = completion.choices[0].message.content or ""
            return text.strip() or INSUFFICIENT_CONTEXT
        except Exception as exc:
            log.error("AIaaS generate failed: %s", exc)
            raise RuntimeError(f"AIaaS error: {exc}") from exc
