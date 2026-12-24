#!/usr/bin/env bash
# One-time setup of the nightly copy to Google Drive (used by deploy/backup.sh).
#   deploy/setup-gdrive.sh            -> prod, Drive folder quality-backups/prod
#   deploy/setup-gdrive.sh staging
#
# What it does:
#   1. installs rclone into ~/.local/bin if it is missing (no sudo)
#   2. makes the rclone remote "gdrive". The server has no browser, so it asks you to run
#        rclone authorize "drive" "eyJzY29wZSI6ImRyaXZlLmZpbGUifQ"
#      on a computer with a browser (Windows: rclone.exe from https://rclone.org/downloads/),
#      sign in with the Google account that should hold the backups, and paste the token line back here.
#      Access is limited to the files rclone itself creates (scope drive.file): it can't see the rest of the Drive.
#   3. puts BACKUP_GDRIVE=gdrive:quality-backups/<env> in .env.<env>
#   4. uploads the newest backup right away (deploy/backup.sh <env> --drive-only) as a test
set -euo pipefail
cd "$(dirname "$0")/.."
ENV="${1:-prod}"
FILE=".env.$ENV"
REMOTE="${GDRIVE_REMOTE:-gdrive}"
DEST="$REMOTE:quality-backups/$ENV"
[ -f "$FILE" ] || { echo "$FILE missing" >&2; exit 1; }

export PATH="$HOME/.local/bin:$PATH"
if ! command -v rclone >/dev/null; then
  echo "== installing rclone into ~/.local/bin (no sudo)"
  case "$(uname -m)" in x86_64) ARCH=amd64;; aarch64|arm64) ARCH=arm64;; armv7l) ARCH=arm-v7;; *) ARCH=386;; esac
  TMPD="$(mktemp -d)"
  curl -fsSL -o "$TMPD/rclone.zip" "https://downloads.rclone.org/rclone-current-linux-$ARCH.zip"
  (cd "$TMPD" && unzip -q rclone.zip)
  mkdir -p "$HOME/.local/bin"
  install -m 755 "$TMPD"/rclone-*/rclone "$HOME/.local/bin/rclone"
  rm -rf "$TMPD"
fi
rclone version | head -1

if rclone listremotes | grep -qx "$REMOTE:"; then
  echo "== rclone remote $REMOTE already exists (remove it with: rclone config delete $REMOTE)"
else
  echo "== making rclone remote $REMOTE (Google Drive)"
  echo
  echo "   The server has no browser. On a computer that has one (Windows: unzip rclone.exe from"
  echo "   https://rclone.org/downloads/ and open a terminal in that folder), run this line:"
  echo
  echo '     rclone authorize "drive" "eyJzY29wZSI6ImRyaXZlLmZpbGUifQ"'
  echo
  echo "   Sign in with the Google account that should hold the backups and press Allow."
  echo "   It then prints a long line that starts with {\"access_token\": ... Copy that whole line."
  echo
  read -r -p "   Paste it here: " TOKEN
  case "$TOKEN" in *refresh_token*) ;; *) echo "that is not the token line (no refresh_token in it)" >&2; exit 1;; esac
  # written into the file, never on a command line (where `ps` would show it), as gdrive-relink.sh does
  CONF="$(rclone config file | tail -1)"
  ( umask 077; mkdir -p "$(dirname "$CONF")"
    printf '\n[%s]\ntype = drive\nscope = drive.file\ntoken = %s\n' "$REMOTE" "$TOKEN" >> "$CONF" )
  unset TOKEN
fi

echo "== checking access"
rclone mkdir "$DEST"
rclone lsd "$REMOTE:quality-backups" >/dev/null
rclone about "$REMOTE:" 2>/dev/null | head -3 || true

if grep -qE '^BACKUP_GDRIVE=' "$FILE"; then
  sed -i "s#^BACKUP_GDRIVE=.*#BACKUP_GDRIVE=$DEST#" "$FILE"
else
  printf '\n# nightly copy to Google Drive (deploy/backup.sh)\nBACKUP_GDRIVE=%s\n' "$DEST" >> "$FILE"
fi
echo "== $FILE: BACKUP_GDRIVE=$DEST"

echo "== uploading the newest backup now (the first time uploads all photos, so it can take a while)"
deploy/backup.sh "$ENV" --drive-only
cat "backups/auto/$ENV/DRIVE_OK"
echo "== done: from now on every nightly backup is also copied to Google Drive ($DEST)"
