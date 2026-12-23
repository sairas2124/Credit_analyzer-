"""Login check for every KistaSathi route. Tokens are Better Auth JWTs (EdDSA / Ed25519), issued by
Neon Auth or by the self-hosted Better Auth server in auth-server/ (for a bank's own server).

Settings (env): KISTA_AUTH_JWKS_URL, KISTA_AUTH_ISSUER, KISTA_AUTH_AUDIENCE (Neon: issuer and audience
are the origin of the Auth URL). Without them every route returns 503: never served open.

Roles (manager, borrower) live in kista.app_user, not in the token, and are enforced here."""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Callable

import jwt
from fastapi import Header, HTTPException, Request

ROLES = ("manager", "borrower")


@dataclass(frozen=True)
class User:
    id: str
    role: str
    name: str


def settings() -> dict | None:
    s = {k: os.environ.get(f"KISTA_AUTH_{k.upper()}") for k in ("jwks_url", "issuer", "audience")}
    return s if all(s.values()) else None


def jwks_key_resolver(jwks_url: str) -> Callable[[str], object]:
    client = jwt.PyJWKClient(jwks_url, cache_keys=True, lifespan=300)
    return lambda token: client.get_signing_key_from_jwt(token).key


def verify(request: Request, authorization: str | None) -> dict:
    s = request.app.state.auth_settings
    if s is None:
        raise HTTPException(503, "auth not configured (set KISTA_AUTH_JWKS_URL, KISTA_AUTH_ISSUER, KISTA_AUTH_AUDIENCE); routes are never served open")
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "missing bearer token")
    token = authorization.split(" ", 1)[1].strip()
    try:
        key = request.app.state.key_resolver(token)
        claims = jwt.decode(token, key=key, algorithms=["EdDSA"], issuer=s["issuer"], audience=s["audience"],
                            options={"require": ["sub", "exp"]})
    except Exception:                                  # reason deliberately not returned
        raise HTTPException(401, "invalid or expired token")
    return claims


def current_user(request: Request, authorization: str | None = Header(None)) -> User:
    claims = verify(request, authorization)
    db = request.app.state.db
    row = db.one("WITH seen AS (INSERT INTO auth_identity (sub, email) VALUES (%s, %s) ON CONFLICT (sub) DO UPDATE "
                 "SET email = EXCLUDED.email WHERE auth_identity.email IS DISTINCT FROM EXCLUDED.email) "
                 "SELECT id, role, display_name FROM app_user WHERE id = %s",
                 (claims["sub"], claims.get("email"), claims["sub"]))
    if row is None:
        raise HTTPException(403, "no KistaSathi role: ask a manager to link your login")
    return User(row["id"], row["role"], row["display_name"])


def require(*roles: str):
    def dep(request: Request, authorization: str | None = Header(None)) -> User:
        u = current_user(request, authorization)
        if u.role not in roles:
            raise HTTPException(403, f"role '{u.role}' may not use this route")
        return u
    return dep
