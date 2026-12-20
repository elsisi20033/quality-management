#!/usr/bin/env bash
# docker compose for one environment.   Usage: deploy/docker.sh prod|staging <compose args...>
#   deploy/docker.sh staging up -d --build
#   deploy/docker.sh staging logs -f web
#   deploy/docker.sh prod ps
set -euo pipefail
cd "$(dirname "$0")/.."
ENV="${1:?usage: deploy/docker.sh prod|staging <docker compose args>}"
shift
FILE=".env.$ENV"
[ -f "$FILE" ] || { echo "$FILE missing — run deploy/make-docker-env.sh $ENV first" >&2; exit 1; }
exec docker compose --env-file "$FILE" "$@"
