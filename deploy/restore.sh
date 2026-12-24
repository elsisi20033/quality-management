#!/usr/bin/env bash
# Restores a backup made by deploy/backup.sh (or any pg_dump -Fc file) into one Docker environment.
# REPLACES that environment's database (and photos, if a media folder is given).
#   deploy/restore.sh staging backups/auto/prod/db/db-20261208-033000.dump backups/auto/prod/media/20261208-033000 --yes
#   deploy/restore.sh prod    backups/auto/prod/db/db-20261208-033000.dump --yes-prod     (database only)
# Before anything is replaced, the current database is saved to backups/before-restore-<env>-<time>.dump.
# The app is stopped while restoring and started again at the end (migrations run on start).
set -euo pipefail
cd "$(dirname "$0")/.."
ENV="${1:?usage: deploy/restore.sh prod|staging <dump> [media folder] --yes|--yes-prod}"
DUMP="${2:?dump file missing}"
shift 2
MEDIA=""; OK=""
for a in "$@"; do
  case "$a" in
    --yes) OK=yes ;;
    --yes-prod) OK=prod ;;
    *) MEDIA="$a" ;;
  esac
done
FILE=".env.$ENV"
[ -f "$FILE" ] || { echo "$FILE missing" >&2; exit 1; }
[ -f "$DUMP" ] || { echo "$DUMP not found" >&2; exit 1; }
[ -z "$MEDIA" ] || [ -d "$MEDIA" ] || { echo "$MEDIA is not a folder" >&2; exit 1; }
if [ "$ENV" = prod ] && [ "$OK" != prod ]; then echo "restoring PROD needs --yes-prod" >&2; exit 1; fi
[ -n "$OK" ] || { echo "this replaces the $ENV data: add --yes" >&2; exit 1; }

DC=(docker compose --env-file "$FILE")
"${DC[@]}" exec -T db pg_restore -l < "$DUMP" > /dev/null || { echo "$DUMP is not a valid dump" >&2; exit 1; }

mkdir -p backups
SAFE="backups/before-restore-$ENV-$(date +%Y%m%d-%H%M%S).dump"
( umask 077; "${DC[@]}" exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$SAFE" )
echo "current $ENV database saved to $SAFE"

sql() { "${DC[@]}" exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -v ON_ERROR_STOP=1 -c "$1"' sh "$1"; }
# each account: is it active, and a fingerprint of its password (to show what the restore brings back)
ACCOUNTS="SELECT username, is_active, left(md5(password), 8) FROM auth_user ORDER BY username"
BEFORE="$(sql "$ACCOUNTS" || true)"

"${DC[@]}" stop nginx mcp web
trap 'echo "starting the app again"; "${DC[@]}" up -d' EXIT

echo "restoring database from $DUMP"
"${DC[@]}" exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner --no-acl --single-transaction' < "$DUMP"

# an old backup brings back keys, connections and sign-ins that were ended since: end them all again
for step in "DELETE FROM django_session" "UPDATE quality_oauthtoken SET revoked = true" \
            "DELETE FROM quality_oauthcode" "UPDATE quality_apitoken SET active = false"; do
  table="$(grep -oE 'django_session|quality_[a-z]+' <<< "$step")"
  found="$(sql "SELECT to_regclass('$table') IS NOT NULL" || echo "?")"
  [ "$found" != f ] || continue   # a backup from before the app had this table
  sql "$step" > /dev/null || { echo "could not run: $step. The app stays stopped; nothing is signed in." >&2; trap - EXIT; exit 1; }
done
echo "everyone is signed out; Claude connections and API keys are ended (turn a key on again from its page)"
CHANGED="$(diff <(echo "$BEFORE") <(sql "$ACCOUNTS") | grep '^[<>]' || true)"
[ -z "$CHANGED" ] || printf '%s\n' "CHECK these accounts (< before the restore, > now): name | active | password fingerprint" "$CHANGED"

if [ -n "$MEDIA" ]; then
  echo "restoring photos from $MEDIA"
  tar -C "$MEDIA" -cf - . | "${DC[@]}" run --rm --no-deps -T --entrypoint sh web \
    -c 'find /data/media -mindepth 1 -delete && tar -C /data/media -xf - \
        && chmod -R u+rwX,go+rX /data/media && find /data/media -type f | wc -l'
  # backups are written with umask 077 (folders 700, files 600); nginx runs as another user and answers 403 on
  # photos it can't read, so the restored folders and files are opened up again (as Django writes them: 755 / 644)
fi
echo "restore done"
