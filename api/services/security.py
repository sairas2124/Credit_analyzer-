"""Role checks for referral and report routes. Credentials come from the environment variable
API_KEYS="key1:analyst,key2:committee,key3:admin" (see .env.example). Without it the protected
routes refuse every request (503): they are never served open."""
from __future__ import annotations

import os

from fastapi import Header, HTTPException


def _keys() -> dict[str, str]:
    raw = os.environ.get("API_KEYS", "")
    out = {}
    for part in raw.split(","):
        if ":" in part:
            k, r = part.split(":", 1)
            out[k.strip()] = r.strip()
    return out


def require(roles: list[str]):
    def dep(x_api_key: str | None = Header(None)) -> str:
        keys = _keys()
        if not keys:
            raise HTTPException(503, "credentials not configured (set API_KEYS); protected routes are never served open")
        role = keys.get(x_api_key or "")
        if role is None:
            raise HTTPException(401, "missing or unknown API key")
        if role not in roles:
            raise HTTPException(403, f"role '{role}' may not use this route")
        return role
    return dep
