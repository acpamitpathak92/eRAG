"""Convenience: ingest every file under knowledge/sources/ into the store."""
import os, sys
from pathlib import Path

os.environ.setdefault("EKIP_CONFIG_PATH", "config/config.yaml")
sys.path.insert(0, "backend")
from app.container import get_container  # noqa: E402

c = get_container()
src = Path("knowledge/sources")
for f in sorted(src.glob("*")):
    if any(conn.can_handle(str(f)) for conn in c.connectors):
        docs = c.ingestion.ingest_uri(str(f))
        print("ingested", [(d.title, d.version, len(d.chunks)) for d in docs])
