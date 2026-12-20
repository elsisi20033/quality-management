#!/usr/bin/env bash
# Signs the server in to Google Drive again (new rclone token), then uploads the newest backup as a check.
# Needed every 7 days while the Google Cloud app is in "Testing" (Google ends the sign-in after 7 days).
#
#   1. On a computer with a browser, with the client of the Google Cloud project:
#        rclone authorize "drive" "<client_id>" "<client_secret>"
#      sign in, press Allow, and keep the token line it prints ({"access_token": ...}).
#   2. Send that line to this script on the server's standard input (it is never printed):
#        ssh server 'cd ~/quality-app && deploy/gdrive-relink.sh prod' < token.json
#
# Writes backups/auto/<env>/DRIVE_LINK_EXPIRES (now + BACKUP_GDRIVE_LINK_DAYS, default 7) so the server page and
# the dashboard warn 2 days before it runs out. BACKUP_GDRIVE_LINK_DAYS=0 (published app): no expiry is tracked.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:$HOME/bin:$PATH"
ENV="${1:-prod}"
FILE=".env.$ENV"
[ -f "$FILE" ] || { echo "$FILE missing" >&2; exit 1; }
cfg() { local v; v="$(grep -E "^$1=" "$FILE" | tail -1 | cut -d= -f2- || true)"; echo "${v:-$2}"; }
DEST="$(cfg BACKUP_GDRIVE "")"
[ -n "$DEST" ] || { echo "BACKUP_GDRIVE is not set in $FILE (run deploy/setup-gdrive.sh first)" >&2; exit 1; }
REMOTE="${DEST%%:*}"
DAYS="$(cfg BACKUP_GDRIVE_LINK_DAYS 7)"

TOKEN="$(cat)"
case "$TOKEN" in *refresh_token*) ;; *) echo "standard input is not an rclone token (no refresh_token)" >&2; exit 1;; esac
# Write the token straight into rclone.conf: `rclone config update` would try to open a browser on the server.
# The token travels in the environment, never on a command line (where `ps` would show it).
CONF="$(rclone config file | tail -1)"
[ -f "$CONF" ] || { echo "rclone config $CONF missing (run deploy/setup-gdrive.sh first)" >&2; exit 1; }
cp -p "$CONF" "$CONF.bak-$(date +%Y%m%d-%H%M%S)"
( umask 077
  TOKEN="$TOKEN" awk -v r="[$REMOTE]" 'BEGIN{t=ENVIRON["TOKEN"]} /^\[/{sec=($0==r)}
    sec && /^token = /{print "token = " t; done=1; next} {print} END{if(!done) exit 3}' "$CONF" > "$CONF.new"
) || { rm -f "$CONF.new"; echo "no token line for remote $REMOTE in $CONF" >&2; exit 1; }
mv "$CONF.new" "$CONF"
unset TOKEN
rclone lsd "$REMOTE:" >/dev/null && echo "== signed in again ($REMOTE)"

ROOT="backups/auto/$ENV"
if [ "$DAYS" -gt 0 ]; then
  date -Iseconds -d "+$DAYS days" > "$ROOT/DRIVE_LINK_EXPIRES"
  echo "== sign-in ends about $(cat "$ROOT/DRIVE_LINK_EXPIRES")"
else
  rm -f "$ROOT/DRIVE_LINK_EXPIRES"
fi
deploy/backup.sh "$ENV" --drive-only
