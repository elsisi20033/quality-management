#!/usr/bin/env bash
# Writes .env.prod or .env.staging for Docker (secrets are random; existing files are kept).
# Host names / public addresses are copied from the current .env (the systemd setup).
#   deploy/make-docker-env.sh staging
#   deploy/make-docker-env.sh prod
set -euo pipefail
cd "$(dirname "$0")/.."
ENV="${1:?usage: deploy/make-docker-env.sh prod|staging}"
FILE=".env.$ENV"
if [ -f "$FILE" ]; then echo "$FILE already exists (delete it to regenerate)"; exit 0; fi

get() { [ -f .env ] && grep -E "^$1=" .env | head -1 | cut -d= -f2- || true; }
rand() { python3 -c "import secrets;print(secrets.token_urlsafe($1))"; }

HOSTS="$(get DJANGO_ALLOWED_HOSTS)"; HOSTS="${HOSTS:-localhost,127.0.0.1}"
if [ "$ENV" = prod ]; then
  PORT=8000; ORIGINS="$(get DJANGO_CSRF_TRUSTED_ORIGINS)"; PUBLIC="$(get DJANGO_PUBLIC_HOSTS)"
  PUBLIC_URL="$(get DJANGO_PUBLIC_URL)"; ISSUER="$(get MCP_ISSUER)"
  SECRET="$(get DJANGO_SECRET_KEY)"   # same key as today: nobody gets logged out at the switch
else
  # staging: LAN / tailnet only — never put it behind the Funnel
  PORT=8100; ORIGINS=""; PUBLIC=""; PUBLIC_URL=""; ISSUER=""
fi
SECRET="${SECRET:-$(rand 50)}"

umask 077
cat > "$FILE" <<ENV
# --- docker compose ---
COMPOSE_PROJECT_NAME=quality-$ENV
APP_ENV_FILE=$FILE
HTTP_PORT=$PORT
# who can open the port: 127.0.0.1 = only through Tailscale (https); 0.0.0.0 = the whole network over plain http,
# where passwords can be read on the way
HTTP_BIND=127.0.0.1
IMAGE_TAG=$ENV
# --- PostgreSQL ---
POSTGRES_DB=quality
POSTGRES_USER=quality
POSTGRES_PASSWORD=$(rand 24)
# --- Django ---
DJANGO_SECRET_KEY=$SECRET
DJANGO_DEBUG=0
DJANGO_ALLOWED_HOSTS=$HOSTS
DJANGO_CSRF_TRUSTED_ORIGINS=$ORIGINS
DJANGO_PUBLIC_HOSTS=$PUBLIC
DJANGO_PUBLIC_URL=$PUBLIC_URL
MCP_ISSUER=$ISSUER
APP_WORKERS=3
ENV
echo "wrote $FILE (port $PORT)"
