"""Postgres access. DATABASE_URL comes from the environment (or .env); it is never printed or logged.
Works with Neon or a bank's own Postgres server (banking secrecy: data can stay on premises)."""
from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
import time

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = Path(__file__).parent / "migrations"


def load_dotenv(path: Path = ROOT / ".env") -> None:
    """Fill missing environment variables from .env without printing anything."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def database_url() -> str | None:
    load_dotenv()
    return os.environ.get("DATABASE_URL") or None


class Database:
    def __init__(self, url: str) -> None:
        self._url = url
        self._pool: ConnectionPool | None = None
        self._returned_at: dict[int, float] = {}

    def __repr__(self) -> str:                       # never show the URL
        return "Database(<DATABASE_URL hidden>)"

    IDLE_CHECK_SECONDS = 30.0

    def _get_pool(self) -> ConnectionPool:
        """Connections are reused: over the internet (Neon) a new TLS connection costs several
        round trips. Single statements run in autocommit (one round trip each); `conn()` wraps
        multi-statement work in one transaction. A connection that sat idle is tested before use,
        because Neon drops connections when its compute scales to zero."""
        if self._pool is None:
            self._pool = ConnectionPool(self._url, min_size=1, max_size=int(os.environ.get("KISTA_DB_POOL_MAX", "8")),
                                        kwargs={"row_factory": dict_row, "options": "-c search_path=kista", "autocommit": True},
                                        check=self._check, reset=self._returned, max_idle=240, open=True, name="kista")
        return self._pool

    def _returned(self, c: psycopg.Connection) -> None:
        self._returned_at[id(c)] = time.monotonic()

    def _check(self, c: psycopg.Connection) -> None:
        last = self._returned_at.get(id(c))
        if last is None or time.monotonic() - last > self.IDLE_CHECK_SECONDS:
            ConnectionPool.check_connection(c)

    @contextmanager
    def conn(self) -> Iterator[psycopg.Connection]:
        """One transaction: committed on success, rolled back on error."""
        with self._get_pool().connection() as c, c.transaction():
            yield c

    def close(self) -> None:
        if self._pool is not None:
            self._pool.close()
            self._pool = None

    def all(self, sql: str, args: Any = None) -> list[dict]:
        with self._get_pool().connection() as c:     # one statement, autocommit
            return list(c.execute(sql, args))

    def one(self, sql: str, args: Any = None) -> dict | None:
        rows = self.all(sql, args)
        return rows[0] if rows else None

    def migrate(self) -> list[str]:
        applied = []
        with self.conn() as c:
            c.execute("CREATE SCHEMA IF NOT EXISTS kista")
            c.execute("CREATE TABLE IF NOT EXISTS kista.schema_migrations (name text PRIMARY KEY, applied_at timestamptz DEFAULT now())")
            done = {r["name"] for r in c.execute("SELECT name FROM kista.schema_migrations")}
            for f in sorted(MIGRATIONS.glob("*.sql")):
                if f.name in done:
                    continue
                c.execute(f.read_text())
                c.execute("INSERT INTO kista.schema_migrations (name) VALUES (%s)", (f.name,))
                applied.append(f.name)
        return applied


if __name__ == "__main__":                            # python -m kista.db  -> apply migrations
    url = database_url()
    if not url:
        raise SystemExit("DATABASE_URL is not set (put it in .env). Nothing was changed.")
    d = Database(url)
    print("applied:", d.migrate() or "nothing new")
    d.close()
