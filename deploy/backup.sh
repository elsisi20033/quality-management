#!/usr/bin/env bash
# Backs up one Docker environment: the PostgreSQL database and the photos (media volume), then deletes old copies.
#   deploy/backup.sh prod        <- the systemd timer runs this every 6 hours (deploy/install-backup-timer.sh)
#   deploy/backup.sh staging
#   deploy/backup.sh prod --drive-only   <- upload the newest backup to Google Drive again, without taking a new one
#
# Writes, under backups/auto/<env>/:
#   db/db-YYYYmmdd-HHMMSS.dump   pg_dump custom format, checked with pg_restore -l before it is kept
#   media/YYYYmmdd-HHMMSS/       the whole photo folder. Photos that did not change are hard links to the
#                                previous copy, so each copy only costs the disk space of the new photos.
#   LAST_OK                      time and size of the last good backup;  backup.log  one line per run
# Restore with deploy/restore.sh.
#
# Settings (environment, or lines in .env.<env>):
#   BACKUP_KEEP_ALL=3         keep every backup from the last 3 days
#   BACKUP_KEEP_DAILY=14      then the first backup of each day, up to 14 days back
#   BACKUP_KEEP_MONTHLY=6     and the first backup of each of the last 6 months
#   BACKUP_COPY_TO=           optional off-machine copy after each run, e.g. user@host:/backups/quality-prod
#                             (rsync over ssh; the remote side gets the same folders, deletions included)
#   BACKUP_GDRIVE=            optional copy to Google Drive (or any rclone remote) after each run, e.g.
#                             gdrive:quality-backups/prod   -- set up once with deploy/setup-gdrive.sh
#                             Drive gets  db/  (the same dumps as here, same retention) and  media/  (one current
#                             copy of the photos; only new photos are uploaded, removed ones go to Drive's trash).
#                             Writes DRIVE_OK after a good upload, DRIVE_FAILED after a failed one.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:$HOME/bin:$PATH"   # rclone may be installed there (deploy/setup-gdrive.sh, no sudo)
ENV="${1:?usage: deploy/backup.sh prod|staging [--drive-only]}"
MODE="${2:-}"
FILE=".env.$ENV"
[ -f "$FILE" ] || { echo "$FILE missing" >&2; exit 1; }

cfg() {  # value from the environment, else from .env.<env>, else the default
  local v="${!1:-}"
  [ -n "$v" ] || v="$(grep -E "^$1=" "$FILE" | tail -1 | cut -d= -f2- || true)"
  echo "${v:-$2}"
}
KEEP_ALL="$(cfg BACKUP_KEEP_ALL 3)"
KEEP_DAILY="$(cfg BACKUP_KEEP_DAILY 14)"
KEEP_MONTHLY="$(cfg BACKUP_KEEP_MONTHLY 6)"
COPY_TO="$(cfg BACKUP_COPY_TO "")"
GDRIVE="$(cfg BACKUP_GDRIVE "")"

DC=(docker compose --env-file "$FILE")
ROOT="backups/auto/$ENV"
STAMP="$(date +%Y%m%d-%H%M%S)"
mkdir -p "$ROOT/db" "$ROOT/media"
chmod 700 backups "$ROOT"   # dumps hold every user's data and password hashes
umask 077

exec 9>"$ROOT/.lock"
flock -n 9 || { echo "another backup of $ENV is running" >&2; exit 1; }

log() { echo "$(date '+%F %T') $*" | tee -a "$ROOT/backup.log"; }
fail() { log "FAILED: $*"; exit 1; }
TMP_DUMP=""; TMP_MEDIA=""
cleanup() { [ -n "$TMP_DUMP" ] && rm -f "$TMP_DUMP"; [ -n "$TMP_MEDIA" ] && rm -rf "$TMP_MEDIA"; true; }
trap cleanup EXIT

# ---------- Google Drive copy (rclone) ----------
# Runs after the local backup is finished and checked, so a Drive problem never costs the local copy.
to_drive() {  # $1 = the media snapshot folder to upload
  local media="$1" out
  command -v rclone >/dev/null || { drive_failed "rclone is not installed (deploy/setup-gdrive.sh)"; return 1; }
  # --drive-use-trash: anything removed from Drive goes to its trash first (kept there 30 days)
  local RC=(rclone --drive-use-trash --transfers 2 --checkers 4 --retries 3 --low-level-retries 10 --stats 0)
  if out="$("${RC[@]}" sync "$ROOT/db" "$GDRIVE/db" --include 'db-*.dump' 2>&1)" \
     && out="$("${RC[@]}" sync "$media" "$GDRIVE/media" 2>&1)" \
     && out="$("${RC[@]}" copyto "$ROOT/LAST_OK" "$GDRIVE/LAST_OK" 2>&1)"; then
    printf '%s\nremote=%s\ndb=%s\nphotos=%s\n' "$(date -Iseconds)" "$GDRIVE" \
      "$(ls -1 "$ROOT/db" | grep -cE '^db-.*\.dump$')" "$(basename "$media")" > "$ROOT/DRIVE_OK"
    rm -f "$ROOT/DRIVE_FAILED"
    log "uploaded to $GDRIVE"
  else
    drive_failed "$(tail -3 <<<"$out" | tr '\n' ' ')"; return 1
  fi
}
drive_failed() { printf '%s\n%s\n' "$(date -Iseconds)" "$1" > "$ROOT/DRIVE_FAILED"; log "FAILED: Google Drive: $1"; }

if [ "$MODE" = "--drive-only" ]; then
  [ -n "$GDRIVE" ] || { echo "BACKUP_GDRIVE is not set in $FILE" >&2; exit 1; }
  LAST="$(ls -1 "$ROOT/media" | grep -E '^[0-9]{8}-[0-9]{6}$' | sort | tail -1 || true)"
  [ -n "$LAST" ] || { echo "no backup in $ROOT yet: run deploy/backup.sh $ENV first" >&2; exit 1; }
  to_drive "$ROOT/media/$LAST"; exit $?
elif [ -n "$MODE" ]; then
  echo "unknown option $MODE" >&2; exit 1
fi

# ---------- database ----------
TMP_DUMP="$ROOT/db/.db-$STAMP.dump.part"
"${DC[@]}" exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$TMP_DUMP" \
  || fail "pg_dump"
TABLES="$("${DC[@]}" exec -T db pg_restore -l < "$TMP_DUMP" | grep -c ' TABLE DATA ' || true)"
[ "${TABLES:-0}" -gt 0 ] || fail "dump has no table data"
DUMP="$ROOT/db/db-$STAMP.dump"
mv "$TMP_DUMP" "$DUMP"; TMP_DUMP=""

# ---------- photos (media volume, read through the web container) ----------
# "path<TAB>size" lists of the container and of the newest copy; only new or changed files are copied.
# (Uploaded photos are never edited in place, so path + size is enough to spot a change.)
PREV="$(ls -1 "$ROOT/media" | grep -E '^[0-9]{8}-[0-9]{6}$' | sort | tail -1 || true)"
TMP_MEDIA="$ROOT/media/.$STAMP.part"
if [ -n "$PREV" ]; then cp -al "$ROOT/media/$PREV" "$TMP_MEDIA"; else mkdir -p "$TMP_MEDIA"; fi

LIST_SRC="$(mktemp)"; LIST_DST="$(mktemp)"; WANT="$(mktemp)"
trap 'cleanup; rm -f "$LIST_SRC" "$LIST_DST" "$WANT"' EXIT
"${DC[@]}" exec -T web find /data/media -type f -printf '%P\t%s\n' | LC_ALL=C sort > "$LIST_SRC" \
  || fail "listing photos"
(cd "$TMP_MEDIA" && find . -type f -printf '%P\t%s\n') | LC_ALL=C sort > "$LIST_DST"

# files gone from the app, or whose size changed: remove from the new copy (the old copy keeps its own link)
LC_ALL=C comm -13 "$LIST_SRC" "$LIST_DST" | cut -f1 | while IFS= read -r f; do rm -f -- "$TMP_MEDIA/$f"; done
# files new or changed in the app: copy them
LC_ALL=C comm -23 "$LIST_SRC" "$LIST_DST" | cut -f1 > "$WANT"
NEW_FILES="$(wc -l < "$WANT" | tr -d ' ')"
if [ "$NEW_FILES" -gt 0 ]; then
  "${DC[@]}" exec -T web tar -C /data/media -cf - -T - < "$WANT" | tar -x -C "$TMP_MEDIA" \
    || fail "copying photos"
fi
find "$TMP_MEDIA" -mindepth 1 -type d -empty -delete
(cd "$TMP_MEDIA" && find . -type f -printf '%P\t%s\n') | LC_ALL=C sort > "$LIST_DST"
cmp -s "$LIST_SRC" "$LIST_DST" || fail "photo copy does not match the app (files or sizes differ)"
mv "$TMP_MEDIA" "$ROOT/media/$STAMP"; TMP_MEDIA=""
PHOTOS="$(wc -l < "$LIST_SRC" | tr -d ' ')"

# ---------- retention ----------
# keep: every backup of the last KEEP_ALL days, the first of each of the last KEEP_DAILY days, of each of the last KEEP_MONTHLY months, and always the newest
prune() {  # $1 = folder, $2 = regex with the YYYYmmdd-HHMMSS stamp as group 1
  local dir="$1" re="$2" cutoff recent months newest name stamp day month last_day=""
  cutoff="$(date -d "-$KEEP_DAILY days" +%Y%m%d)"
  recent="$(date -d "-$KEEP_ALL days" +%Y%m%d)"
  months="$(ls -1 "$dir" | sed -nE "s/$re/\1/p" | cut -c1-6 | LC_ALL=C sort -u | tail -n "$KEEP_MONTHLY")"
  newest="$(ls -1 "$dir" | grep -E "$re" | LC_ALL=C sort | tail -1 || true)"
  declare -A first=()
  for name in $(ls -1 "$dir" | grep -E "$re" | LC_ALL=C sort); do
    stamp="$(sed -nE "s/$re/\1/p" <<<"$name")"; day="${stamp:0:8}"; month="${stamp:0:6}"
    if [ -z "${first[$month]:-}" ]; then
      first[$month]=1
      if grep -qx "$month" <<<"$months"; then last_day="$day"; continue; fi
    fi
    [ "$day" -ge "$recent" ] && continue
    if [ "$day" -ge "$cutoff" ] && [ "$day" != "$last_day" ]; then last_day="$day"; continue; fi   # the day's first
    [ "$name" = "$newest" ] && continue
    rm -rf -- "${dir:?}/$name"; log "deleted old $dir/$name"
  done
}
prune "$ROOT/db" '^db-([0-9]{8}-[0-9]{6})\.dump$'
prune "$ROOT/media" '^([0-9]{8}-[0-9]{6})$'

SIZE="$(du -h "$DUMP" | cut -f1)"
log "OK $ENV: db $(basename "$DUMP") ($SIZE, $TABLES tables) + $PHOTOS photos ($NEW_FILES new) in media/$STAMP"
printf '%s\ndb=%s\nphotos=%s\n' "$(date -Iseconds)" "$DUMP" "$ROOT/media/$STAMP" > "$ROOT/LAST_OK"

# ---------- optional off-machine copy ----------
COPY_FAILED=0
if [ -n "$COPY_TO" ]; then
  rsync -aH --delete --exclude '.lock' --exclude '*.part' "$ROOT/" "$COPY_TO/" \
    && log "copied to $COPY_TO" || { log "FAILED: copy to $COPY_TO"; COPY_FAILED=1; }
fi
if [ -n "$GDRIVE" ]; then
  to_drive "$ROOT/media/$STAMP" || COPY_FAILED=1
fi
exit "$COPY_FAILED"   # non-zero shows up as a failed run in systemd, but the local backup above is kept
