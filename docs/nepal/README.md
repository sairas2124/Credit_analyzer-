# KistaSathi: run steps

KistaSathi is a Nepal credit analyzer, home loans first, with an instalment tracker. It works from
rules and calculations only; there is no machine-learning default prediction. A manager decides.
Every NRB value is shown as **unverified** until a named person checks it against the current NRB
text. No regulatory compliance is claimed.

It runs as three processes:

| Process | Port | Start |
|---|---|---|
| Better Auth login server (self-hosted; Neon Auth can replace it) | 3100 | `make kista-auth` |
| KistaSathi API (FastAPI) | 8100 | `make kista-api` |
| Web app (React; KistaSathi is at `/k`) | 5173 | `cd frontend && npm run dev` |

They share one Postgres database (`DATABASE_URL`). It can be Neon, or a Postgres server on the
bank's own premises so that data stays inside the bank (banking secrecy). The US PD model in
`src/` is not involved.

## First run on a laptop
```bash
# 0. Postgres: a local server, or Neon. Put the URL in .env (never commit it):
#    DATABASE_URL=postgresql://...      (unset means local postgresql:///kistasathi_dev)
createdb kistasathi_dev                 # local only
createdb kistasathi_test                # for the tests (dropped and rebuilt on each run)

# 1. Packages
make kista-setup                        # Python extras + auth-server packages
make frontend-setup                     # web app packages (if not done already)

# 2. Secrets in .env (see .env.example):
#    BETTER_AUTH_SECRET=<openssl rand -hex 32>
#    BETTER_AUTH_URL=http://127.0.0.1:3100

# 3. Tables (KistaSathi schema "kista" and login schema "kista_auth")
make kista-migrate

# 4. Start the three processes, each in its own terminal
make kista-auth
make kista-api
cd frontend && npm run dev

# 5. Open http://127.0.0.1:5173/k and create a login ("New here? Create a login").
#    The first manager is granted from the command line. To find your user id, run:
#    psql -d kistasathi_dev -c 'select id, email from kista_auth."user"'
make kista-grant USER_ID=<that id> ROLE=manager NAME="Your Name"

# 6. Optional: example data. Every row is labelled example and every name starts with "Example".
make kista-example
#    To link a borrower login to the first example borrower:
#    . kista/env.sh && .venv/bin/python -m kista.example_data --link-borrower-email <their email>
```
`kista/env.sh` reads `.env` as plain `KEY=value` lines. It never runs `.env` as a script, so a Neon URL
containing `&` is safe. Variables already set in your shell take precedence over `.env`.

Better Auth encrypts its signing key with `BETTER_AUTH_SECRET`. If you change the secret, clear
the old key so a new one is made: `psql -d kistasathi_dev -c 'delete from kista_auth.jwks'`.

Borrowers create their own login. A manager then links it to the borrower record from the
dashboard ("Link borrower login"). The borrower must have signed in once first.

## With Neon Auth instead of the self-hosted server
1. Enable Auth in the Neon console (Settings > Better Auth). Copy the Auth URL.
2. In `.env`, set:
   * `KISTA_AUTH_JWKS_URL` to `<Auth URL>/.well-known/jwks.json`
   * `KISTA_AUTH_ISSUER` and `KISTA_AUTH_AUDIENCE` to the origin of the Auth URL
3. Build the web app with `VITE_KISTA_AUTH_URL=<Auth URL>`.

**This path is written but not tested.** See `BLOCKED.md`.

## Tests
```bash
make kista-test                                     # API, rules and role tests (Postgres needed)
cd frontend && npx vitest run                       # UI tests, including the "screens apply no rules" guard
cd frontend && npx playwright test -c kista.playwright.config.ts   # needs the three processes + example data
```

## Where things are
| What | Where |
|---|---|
| Rules (one file, versioned by effective date) | `configs/nepal/nrb_rules.yaml` |
| Calculations | `kista/calc/` (`loan.py`, `assess.py`, `tools.py`, `servicing.py`, `monitor.py`, `statement.py`, `fmt.py`) |
| API routes | `kista/routers/` |
| Schema | `kista/migrations/001_init.sql` (`decision_log`, `payment_event` and `consent` are append-only) |
| Screens | `frontend/src/kista/screens/` |
| Plan and blocked items | `docs/nepal/PLAN.md`, `docs/nepal/BLOCKED.md` |
