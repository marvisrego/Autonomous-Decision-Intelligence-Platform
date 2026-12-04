"""Vercel ASGI entrypoint; the package remains importable through uv locally."""

import sys
from pathlib import Path

# Vercel installs dependencies without installing the project itself.
sys.path.insert(0, str(Path(__file__).resolve().parent / "backend" / "src"))

from aegis.api import app  # noqa: E402

app.frontend("/", directory=Path(__file__).parent / "frontend" / "dist", check_dir=False)

__all__ = ["app"]
