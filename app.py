"""Vercel ASGI entrypoint; the package remains importable through uv locally."""

from pathlib import Path

from aegis.api import app

app.frontend("/", directory=Path(__file__).parent / "frontend" / "dist", check_dir=False)

__all__ = ["app"]
