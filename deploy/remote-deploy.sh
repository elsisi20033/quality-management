#!/usr/bin/env bash
# Runs on the server when the GitHub "Deploy" workflow connects. The workflow's key is limited to this script in
# ~/.ssh/authorized_keys (one line):
#   command="/home/ubuntu/quality-app/deploy/remote-deploy.sh",restrict ssh-ed25519 AAAA... github-actions-deploy
# By hand on the server:  deploy/remote-deploy.sh staging   |   deploy/remote-deploy.sh prod
#
# Steps: take main from GitHub (git reset --hard: changes made by hand to tracked files on the server are lost;
# .env.*, backups/ and the other ignored files are kept), back up prod first, rebuild and restart that
# environment, wait until it is healthy.
set -euo pipefail
cd "$(dirname "$0")/.."
ENV="${SSH_ORIGINAL_COMMAND:-${1:-}}"
case "$ENV" in
  staging|prod) ;;
  *) echo "usage: remote-deploy.sh staging|prod" >&2; exit 2 ;;
esac

exec 9>/tmp/quality-deploy.lock
flock 9

OLD="$(git rev-parse --short HEAD)"
git fetch --quiet origin main
git reset --hard --quiet origin/main
echo "== code: $OLD -> $(git log -1 --format='%h %s')"

if [ "$ENV" = prod ]; then
  echo "== backup of prod before deploying"
  deploy/backup.sh prod
fi

echo "== building and starting $ENV"
deploy/docker.sh "$ENV" up -d --build --wait
# nginx's image never changes, so `up` leaves it running on the old deploy/nginx.conf (a bind-mounted file that
# git replaces): restart it so config changes apply and it looks up the new web / mcp containers (~1 s)
deploy/docker.sh "$ENV" restart nginx
deploy/docker.sh "$ENV" ps
docker image prune -f >/dev/null || true
echo "== $ENV deployed"
