"""GitLab wiki connector via the GitLab REST API.

Dependency-free (stdlib urllib), matching the LLM providers. Accepts a normal
browser wiki URL, e.g.:

    https://gitlab.com/my-group/my-project/-/wikis/Onboarding/Setup

and resolves the project + page through the API. Needs a personal/project
access token with `read_api` scope in GITLAB_TOKEN (.env); the GitLab base
URL (gitlab.com or a self-hosted instance) is non-secret and lives in
config/providers/gitlab.yaml.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from urllib.parse import quote, unquote, urlparse

from app.constants import ERROR_DETAIL_MAX_CHARS
from app.domain.models import KnowledgeDocument
from app.infrastructure.connectors.common import make_doc


class GitLabWikiConnector:
    name = "gitlab_wiki"

    def __init__(self, base_url: str, token: str) -> None:
        self._base_url = base_url.rstrip("/")
        self._token = token

    def can_handle(self, uri: str) -> bool:
        return "/-/wikis/" in uri

    def load(self, uri: str) -> list[KnowledgeDocument]:
        if not self._token:
            raise ValueError("GitLab token not configured (set GITLAB_TOKEN in .env).")
        project_path, slug = self._parse(uri)
        project_id = self._get(f"/api/v4/projects/{quote(project_path, safe='')}")["id"]
        page = self._get(f"/api/v4/projects/{project_id}/wikis/{quote(slug, safe='')}")
        title = page.get("title") or slug
        body = page.get("content") or ""
        return [make_doc(source=self.name, uri=uri, title=title, text=body)]

    @staticmethod
    def _parse(uri: str) -> tuple[str, str]:
        path = urlparse(uri).path.strip("/")
        project_path, _, wiki_part = path.partition("/-/wikis/")
        if not wiki_part:
            raise ValueError(f"Not a GitLab wiki URL: {uri}")
        return project_path, unquote(wiki_part)

    def _get(self, path: str) -> dict:
        req = urllib.request.Request(
            f"{self._base_url}{path}", headers={"PRIVATE-TOKEN": self._token},
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "ignore")[:ERROR_DETAIL_MAX_CHARS]
            raise ValueError(f"GitLab API HTTP {exc.code}: {detail}") from exc
