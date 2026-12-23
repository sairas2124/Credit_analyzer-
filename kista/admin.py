"""Bootstrap roles: python -m kista.admin grant <auth_user_id> manager "Name"
(the first manager must be granted here; later borrower logins are linked by a manager in the app)."""
from __future__ import annotations

import sys

from kista.db import Database, database_url


def main(argv: list[str]) -> None:
    if len(argv) != 4 or argv[0] != "grant" or argv[2] not in ("manager", "borrower"):
        raise SystemExit('usage: python -m kista.admin grant <auth_user_id> manager|borrower "Name"')
    url = database_url()
    if not url:
        raise SystemExit("DATABASE_URL is not set")
    db = Database(url)
    db.migrate()
    with db.conn() as c:
        c.execute("INSERT INTO app_user (id, role, display_name) VALUES (%s, %s, %s) ON CONFLICT (id) DO UPDATE SET role = EXCLUDED.role, display_name = EXCLUDED.display_name",
                  (argv[1], argv[2], argv[3]))
    db.close()
    print(f"granted role {argv[2]}")


if __name__ == "__main__":
    main(sys.argv[1:])
