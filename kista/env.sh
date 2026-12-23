# Sourced by the kista-* make targets. Loads .env (never printed), then fills local defaults.
# DATABASE_URL: Neon or a bank's own Postgres; unset means the local dev database.
set -a
if [ -f .env ]; then . ./.env; fi
set +a
if [ -z "$DATABASE_URL" ]; then DATABASE_URL="postgresql:///kistasathi_dev"; fi
if [ -z "$BETTER_AUTH_URL" ]; then BETTER_AUTH_URL="http://127.0.0.1:3100"; fi
if [ -z "$KISTA_AUTH_JWKS_URL" ]; then KISTA_AUTH_JWKS_URL="$BETTER_AUTH_URL/auth/.well-known/jwks.json"; fi
if [ -z "$KISTA_AUTH_ISSUER" ]; then KISTA_AUTH_ISSUER="$BETTER_AUTH_URL"; fi
if [ -z "$KISTA_AUTH_AUDIENCE" ]; then KISTA_AUTH_AUDIENCE="$BETTER_AUTH_URL"; fi
export DATABASE_URL BETTER_AUTH_URL KISTA_AUTH_JWKS_URL KISTA_AUTH_ISSUER KISTA_AUTH_AUDIENCE
