# Sourced by the kista-* make targets. Reads .env WITHOUT executing it (values such as a Neon URL
# contain '&', which a shell would treat as an operator), never prints a value, then fills local
# defaults. Variables already set in the environment win over .env.
if [ -f .env ]; then
  while IFS= read -r line || [ -n "$line" ]; do
    case "$line" in ''|\#*) continue ;; esac
    key=${line%%=*}
    val=${line#*=}
    case "$key" in ''|*[!A-Za-z0-9_]*) continue ;; esac
    case "$val" in
      \"*\") val=${val#\"}; val=${val%\"} ;;
      \'*\') val=${val#\'}; val=${val%\'} ;;
    esac
    eval "cur=\${$key:-}"
    if [ -z "$cur" ]; then export "$key=$val"; fi
  done < .env
fi
if [ -z "$DATABASE_URL" ]; then DATABASE_URL="postgresql:///kistasathi_dev"; fi
if [ -z "$BETTER_AUTH_URL" ]; then BETTER_AUTH_URL="http://127.0.0.1:3100"; fi
if [ -z "$KISTA_AUTH_JWKS_URL" ]; then KISTA_AUTH_JWKS_URL="$BETTER_AUTH_URL/auth/.well-known/jwks.json"; fi
if [ -z "$KISTA_AUTH_ISSUER" ]; then KISTA_AUTH_ISSUER="$BETTER_AUTH_URL"; fi
if [ -z "$KISTA_AUTH_AUDIENCE" ]; then KISTA_AUTH_AUDIENCE="$BETTER_AUTH_URL"; fi
export DATABASE_URL BETTER_AUTH_URL KISTA_AUTH_JWKS_URL KISTA_AUTH_ISSUER KISTA_AUTH_AUDIENCE
