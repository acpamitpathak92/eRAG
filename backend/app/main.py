"""FastAPI application factory + structured logging bootstrap."""
from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.routes import router as v1_router
from app.config import load_settings


def _setup_logging(level: str, log_dir: str) -> None:
    Path(log_dir).mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(Path(log_dir) / "ekip.log", encoding="utf-8"),
        ],
    )


def create_app() -> FastAPI:
    s = load_settings()
    _setup_logging(s.logging.level, s.logging.dir)
    app = FastAPI(title=s.app.name, version="1.0.0")
    wildcard = s.app.cors_origins == ["*"]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=s.app.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
        # credentials (cookies/auth headers) cannot be combined with wildcard origin
        allow_credentials=not wildcard,
    )
    app.include_router(v1_router)
    return app


app = create_app()
