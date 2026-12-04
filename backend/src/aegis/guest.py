"""Opaque browser sessions and limits for public live analysis."""

import hashlib
import re

OWNER_PREFIX = "guest:"
COOKIE = "__Host-aegis-guest"
SESSION_SECONDS = 86_400
DAILY_SESSION_LIMIT = 2
DAILY_SITE_LIMIT = 8


def guest_owner(token: str) -> str | None:
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        return None
    return OWNER_PREFIX + hashlib.sha256(token.encode("ascii")).hexdigest()
