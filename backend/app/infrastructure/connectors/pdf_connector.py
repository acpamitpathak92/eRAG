"""PDF connector: extracts text from local PDF files.

pypdf is the only binary-parsing dependency this introduces; it preserves
reading order, not layout, so multi-column PDFs may interleave columns.
Imported lazily so the dependency is only required when PDFs are actually
ingested.
"""
from __future__ import annotations

from pathlib import Path

from app.domain.models import KnowledgeDocument
from app.infrastructure.connectors.common import make_doc


class PdfConnector:
    name = "pdf"

    def can_handle(self, uri: str) -> bool:
        return uri.lower().endswith(".pdf")

    def load(self, uri: str) -> list[KnowledgeDocument]:
        from pypdf import PdfReader

        reader = PdfReader(uri)
        text = "\n\n".join(page.extract_text() or "" for page in reader.pages)
        if not text.strip():
            raise ValueError(
                f"No extractable text in PDF: {uri} (scanned/image-only PDFs need OCR first)"
            )
        return [make_doc(source=self.name, uri=uri, title=Path(uri).stem, text=text)]
