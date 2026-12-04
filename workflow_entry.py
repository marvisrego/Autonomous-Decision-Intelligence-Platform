"""Expose the existing workflow registry at a Vercel-resolvable source path."""

import sys
from pathlib import Path

# Workflow invocations run in a separate function from the ASGI app.
sys.path.insert(0, str(Path(__file__).resolve().parent / "backend" / "src"))

from aegis.workflows import wf as wf  # noqa: E402
