"""SharePoint Online connector via Microsoft Graph (app-only, client credentials).

Dependency-free (stdlib urllib), matching the LLM providers. Accepts a normal
browser SharePoint page URL, e.g.:

    https://contoso.sharepoint.com/sites/Engineering/SitePages/Onboarding.aspx

and resolves the site + page through Graph. Requires an Azure AD app
registration granted the *application* permission `Sites.Read.All` with
admin consent. tenant_id/client_id are non-secret and live in
config/providers/sharepoint.yaml; the client secret is read from
SHAREPOINT_CLIENT_SECRET (.env) and never logged.

Unverified against a live tenant (no test tenant available in this repo) —
the Graph "site pages" + canvasLayout shape is per current Graph API docs;
re-check field names if Microsoft changes the schema.
"""
from __future__ import annotations

import html
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from urllib.parse import urlparse

from app.constants import (
    ERROR_DETAIL_MAX_CHARS,
    HTML_TAG_PATTERN,
    MS_OAUTH_BASE_URL,
    SHAREPOINT_GRAPH_BASE,
    SHAREPOINT_GRAPH_SCOPE,
)
from app.domain.models import KnowledgeDocument
from app.infrastructure.connectors.common import make_doc

_WHITESPACE = re.compile(r"[ \t]+")


def _strip_html(fragment: str) -> str:
    text = HTML_TAG_PATTERN.sub(" ", fragment)
    text = html.unescape(text)
    return _WHITESPACE.sub(" ", text).strip()


class SharePointConnector:
    name = "sharepoint"

    def __init__(self, tenant_id: str, client_id: str, client_secret: str) -> None:
        self._tenant_id = tenant_id
        self._client_id = client_id
        self._client_secret = client_secret

    def can_handle(self, uri: str) -> bool:
        return ".sharepoint.com" in uri.lower()

    def load(self, uri: str) -> list[KnowledgeDocument]:
        if not (self._tenant_id and self._client_id and self._client_secret):
            raise ValueError(
                "SharePoint app credentials not configured: set tenant_id/client_id "
                "in config/providers/sharepoint.yaml and SHAREPOINT_CLIENT_SECRET in .env."
            )
        hostname, site_path, page_name = self._parse(uri)
        token = self._get_token()
        site_id = self._graph_get(f"/sites/{hostname}:/{site_path}", token)["id"]
        pages = self._graph_get(
            f"/sites/{site_id}/pages?$filter=name eq '{page_name}'", token
        ).get("value") or []
        if not pages:
            raise ValueError(f"Page '{page_name}' not found on site '{site_path}'.")
        page = self._graph_get(
            f"/sites/{site_id}/pages/{pages[0]['id']}/microsoft.graph.sitePage?$expand=canvasLayout",
            token,
        )
        text = self._extract_text(page)
        if not text.strip():
            raise ValueError(f"No extractable text on SharePoint page: {uri}")
        return [make_doc(source=self.name, uri=uri, title=page.get("title") or page_name, text=text)]

    @staticmethod
    def _parse(uri: str) -> tuple[str, str, str]:
        parsed = urlparse(uri)
        parts = parsed.path.strip("/").split("/")
        if "SitePages" not in parts:
            raise ValueError(f"Not a SharePoint page URL: {uri}")
        idx = parts.index("SitePages")
        return parsed.hostname or "", "/".join(parts[:idx]), parts[idx + 1]

    def _get_token(self) -> str:
        body = urllib.parse.urlencode({
            "grant_type": "client_credentials",
            "client_id": self._client_id,
            "client_secret": self._client_secret,
            "scope": SHAREPOINT_GRAPH_SCOPE,
        }).encode()
        req = urllib.request.Request(
            f"{MS_OAUTH_BASE_URL}/{self._tenant_id}/oauth2/v2.0/token",
            data=body,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read())["access_token"]
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "ignore")[:ERROR_DETAIL_MAX_CHARS]
            raise ValueError(f"SharePoint auth failed (HTTP {exc.code}): {detail}") from exc

    @staticmethod
    def _graph_get(path: str, token: str) -> dict:
        req = urllib.request.Request(
            f"{SHAREPOINT_GRAPH_BASE}{path}",
            headers={"Authorization": f"Bearer {token}"},
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "ignore")[:ERROR_DETAIL_MAX_CHARS]
            raise ValueError(f"Graph API HTTP {exc.code}: {detail}") from exc

    @staticmethod
    def _extract_text(page: dict) -> str:
        chunks: list[str] = []
        for section in page.get("canvasLayout", {}).get("horizontalSections", []):
            for column in section.get("columns", []):
                for webpart in column.get("webparts", []):
                    fragment = webpart.get("innerHtml") or ""
                    if fragment:
                        chunks.append(_strip_html(fragment))
        return "\n\n".join(c for c in chunks if c)
