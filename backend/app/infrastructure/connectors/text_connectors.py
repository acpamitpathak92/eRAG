"""File connectors that normalize raw sources into KnowledgeDocuments.

Adding a new source = adding a new connector class (Open/Closed). Existing
connectors and the ingestion pipeline never change. PDF/SharePoint/GitLab
connectors slot in here later with the same IConnector shape (see
pdf_connector.py, sharepoint_connector.py, gitlab_connector.py).

Document ids are derived deterministically from the source URI so that
re-ingesting the same file is idempotent (it versions in place rather than
creating duplicates).
"""
from __future__ import annotations

import json
from pathlib import Path

from app.domain.models import KnowledgeDocument
from app.infrastructure.connectors.common import make_doc


class MarkdownConnector:
    name = "markdown"

    def can_handle(self, uri: str) -> bool:
        return uri.lower().endswith((".md", ".markdown"))

    def load(self, uri: str) -> list[KnowledgeDocument]:
        return [make_doc(source=self.name, uri=uri, title=Path(uri).stem,
                         text=Path(uri).read_text("utf-8"))]


class TxtConnector:
    name = "txt"

    def can_handle(self, uri: str) -> bool:
        return uri.lower().endswith(".txt")

    def load(self, uri: str) -> list[KnowledgeDocument]:
        return [make_doc(source=self.name, uri=uri, title=Path(uri).stem,
                         text=Path(uri).read_text("utf-8"))]


class JsonConnector:
    name = "json"

    def can_handle(self, uri: str) -> bool:
        return uri.lower().endswith(".json")

    def load(self, uri: str) -> list[KnowledgeDocument]:
        data = json.loads(Path(uri).read_text("utf-8"))
        records = data if isinstance(data, list) else [data]
        docs = []
        for i, rec in enumerate(records):
            if isinstance(rec, dict):
                title = str(rec.get("title", f"{Path(uri).stem}#{i}"))
                body = rec.get("text", json.dumps(rec, indent=2))
            else:
                title, body = f"{Path(uri).stem}#{i}", json.dumps(rec, indent=2)
            docs.append(make_doc(source=self.name, uri=uri, title=title,
                                 text=str(body), suffix=f"#{i}"))
        return docs
