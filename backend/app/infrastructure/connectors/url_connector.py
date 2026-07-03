"""Generic HTTP/HTTPS connector: fetches any public webpage and extracts text.

Dependency-free (stdlib urllib). Handles static/server-rendered HTML pages.
JavaScript-heavy single-page apps (React, Angular, Vue) will return the
bare shell HTML with little useful text — for those, copy the text manually
and ingest as a .txt file instead.

Listed last in connectors.enabled so it acts as a catch-all for any web URL
not already handled by SharePoint or GitLab connectors.
"""
from __future__ import annotations

import html
import re
import urllib.error
import urllib.request
from urllib.parse import urlparse

from app.constants import ERROR_DETAIL_MAX_CHARS, HTML_TAG_PATTERN
from app.domain.models import KnowledgeDocument
from app.infrastructure.connectors.common import make_doc

# Remove entire <script> and <style> blocks including their content
_NOISY_BLOCKS = re.compile(
    r"<(script|style|nav|header|footer|aside)[^>]*>.*?</(script|style|nav|header|footer|aside)>",
    re.IGNORECASE | re.DOTALL,
)
_TITLE_RE    = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_MULTI_SPACE = re.compile(r"[ \t]+")
_MULTI_NL    = re.compile(r"\n{3,}")

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; EKIP/1.0)",
    "Accept":     "text/html,application/xhtml+xml,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


class UrlConnector:
    name = "url"

    def can_handle(self, uri: str) -> bool:
        return uri.lower().startswith(("http://", "https://"))

    def load(self, uri: str) -> list[KnowledgeDocument]:
        req = urllib.request.Request(uri, headers=_HEADERS)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                content_type = resp.headers.get("Content-Type", "")
                raw = resp.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "ignore")[:ERROR_DETAIL_MAX_CHARS]
            raise ValueError(f"HTTP {exc.code} fetching {uri}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise ValueError(f"Could not reach {uri}: {exc.reason}") from exc

        if "application/pdf" in content_type:
            raise ValueError(
                f"{uri} returned a PDF. Download it locally and use the pdf connector instead."
            )

        # detect charset
        charset = "utf-8"
        if "charset=" in content_type:
            charset = content_type.split("charset=")[-1].split(";")[0].strip()
        body = raw.decode(charset, errors="replace")

        title = self._extract_title(body) or urlparse(uri).path.strip("/").split("/")[-1] or uri
        text  = self._html_to_text(body)

        if len(text.split()) < 30:
            raise ValueError(
                f"Too little text extracted from {uri}. "
                "The page may require JavaScript to render, or be behind a login."
            )

        return [make_doc(source=self.name, uri=uri, title=title, text=text)]

    @staticmethod
    def _extract_title(html_body: str) -> str:
        m = _TITLE_RE.search(html_body)
        return html.unescape(m.group(1)).strip() if m else ""

    @staticmethod
    def _html_to_text(html_body: str) -> str:
        text = _NOISY_BLOCKS.sub(" ", html_body)       # drop script/style/nav/footer
        text = HTML_TAG_PATTERN.sub(" ", text)          # strip remaining tags
        text = html.unescape(text)                      # &amp; → & etc.
        text = _MULTI_SPACE.sub(" ", text)              # collapse spaces/tabs
        lines = [l.strip() for l in text.splitlines() if l.strip()]
        return _MULTI_NL.sub("\n\n", "\n".join(lines)).strip()
