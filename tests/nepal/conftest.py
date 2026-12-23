"""KistaSathi test fixtures. DB tests use KISTA_TEST_DATABASE_URL (default: local postgresql:///kistasathi_test);
the kista schema is dropped and rebuilt, so never point this at a real database. They skip when no
Postgres is reachable. Tokens are signed with a throwaway Ed25519 key (same algorithm as Better Auth)."""
from __future__ import annotations

import os
import time

import jwt
import psycopg
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

TEST_URL = os.environ.get("KISTA_TEST_DATABASE_URL", "postgresql:///kistasathi_test")
ISS = "http://auth.test"


def _reachable() -> bool:
    try:
        psycopg.connect(TEST_URL, connect_timeout=2).close()
        return True
    except Exception:
        return False


DB_OK = _reachable()


@pytest.fixture(scope="session")
def signing_key():
    return Ed25519PrivateKey.generate()


@pytest.fixture()
def db():
    if not DB_OK:
        pytest.skip("no test Postgres reachable (set KISTA_TEST_DATABASE_URL)")
    if "test" not in TEST_URL:
        pytest.exit("KISTA_TEST_DATABASE_URL must name a test database")
    from kista.db import Database
    with psycopg.connect(TEST_URL, autocommit=True) as c:
        c.execute("DROP SCHEMA IF EXISTS kista CASCADE")
    d = Database(TEST_URL)
    d.migrate()
    yield d
    d.close()


@pytest.fixture()
def app(db, signing_key, tmp_path):
    os.environ["KISTA_NO_AUTOLOAD"] = "1"
    from kista.app import create_app
    pub = signing_key.public_key()
    return create_app(db=db, auth_settings={"jwks_url": "unused", "issuer": ISS, "audience": ISS},
                      key_resolver=lambda token: pub, log_file=tmp_path / "kista.jsonl")


@pytest.fixture()
def token(signing_key):
    def make(sub: str, email: str | None = None, exp_in: int = 600, key=None, iss: str = ISS) -> str:
        now = int(time.time())
        return jwt.encode({"sub": sub, "email": email or f"{sub}@example.test", "iss": iss, "aud": iss,
                           "iat": now, "exp": now + exp_in}, key or signing_key, algorithm="EdDSA")
    return make


@pytest.fixture()
def client(app):
    from fastapi.testclient import TestClient
    return TestClient(app)


@pytest.fixture()
def users(db, token):
    """manager M1, borrowers B1 and B2 with their own borrower records (example data)."""
    with db.conn() as c:
        for uid, role, name in (("m1", "manager", "Example Manager"), ("b1", "borrower", "Example Borrower One"),
                                ("b2", "borrower", "Example Borrower Two")):
            c.execute("INSERT INTO app_user (id, role, display_name) VALUES (%s, %s, %s)", (uid, role, name))
    return {u: {"Authorization": f"Bearer {token(u)}"} for u in ("m1", "b1", "b2")}
