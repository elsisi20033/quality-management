#!/usr/bin/env bash
# Runs on the server when the GitHub "Deploy" workflow connects. The workflow's key is limited to this script in
# ~/.ssh/authorized_keys (one line):
#   command="/home/ubuntu/quality-app/deploy/remote-deploy.sh",restrict ssh-ed25519 AAAA... github-actions-deploy
# By hand on the server:  deploy/remote-deploy.sh staging   |   deploy/remote-deploy.sh prod
# Back to the version before (workflow «Rollback»):  deploy/remote-deploy.sh prod rollback
#   It refuses when the newer version changed the database's tables (the old code may not work with them); after
#   someone reviewed those changes:  deploy/remote-deploy.sh prod rollback reviewed
#
# Steps: take main from GitHub (git reset --hard: changes made by hand to tracked files on the server are lost;
# .env.*, backups/ and the other ignored files are kept), back up prod first, rebuild and restart that
# environment, wait until it is healthy. The images of the last versions that worked are kept, so going back doesn't
# build anything (deploy/versions.sh).
set -euo pipefail
cd "$(dirname "$0")/.."
# «staging» or «prod», and the commit that passed CI (left out by hand: main as it is now)
read -r ENV COMMIT REVIEWED _ <<< "${SSH_ORIGINAL_COMMAND:-$*}" || true
case "$ENV" in
  staging|prod) ;;
  *) echo "usage: remote-deploy.sh staging|prod" >&2; exit 2 ;;
esac

BACK=""
if [ "$COMMIT" = rollback ]; then BACK=yes; COMMIT=""; fi
[[ "$COMMIT" =~ ^([0-9a-f]{40})?$ ]] || { echo "not a commit: $COMMIT" >&2; exit 3; }

# in the app's own folder: anyone on the server can make or hold a file in /tmp
exec 9>.git/quality-deploy.lock
flock -w 1800 9 || { echo "another deploy is still running" >&2; exit 4; }

OLD="$(git rev-parse --short HEAD)"
. deploy/versions.sh   # read now: the reset below can change the file

if [ -n "$BACK" ]; then
  roll_back "$ENV" "$REVIEWED"
  exit 0
fi

git fetch --quiet origin main
COMMIT="${COMMIT:-$(git rev-parse origin/main)}"
git merge-base --is-ancestor "$COMMIT" origin/main || { echo "$COMMIT is not on main" >&2; exit 5; }
# two CI runs can finish in the wrong order: staging doesn't go back to the older one
if [ "$ENV" = staging ] && [ "$COMMIT" != "$(git rev-parse HEAD)" ] && git merge-base --is-ancestor "$COMMIT" HEAD; then
  echo "== staging already has newer code than $COMMIT"; exit 0
fi
git reset --hard --quiet "$COMMIT"
echo "== code: $OLD -> $(git log -1 --format='%h %s')"

if [ "$ENV" = prod ]; then
  echo "== backup of prod before deploying"
  deploy/backup.sh prod
fi

echo "== building and starting $ENV"
started "$ENV" "$COMMIT"
deploy/docker.sh "$ENV" up -d --build --wait --remove-orphans
worked "$ENV" "$COMMIT"
# nginx's image never changes, so `up` leaves it running on the old deploy/nginx.conf (a bind-mounted file that
# git replaces): restart it so config changes apply and it looks up the new web / mcp containers (~1 s)
deploy/docker.sh "$ENV" restart nginx
deploy/docker.sh "$ENV" ps
docker image prune -f >/dev/null || true
echo "== $ENV deployed"
