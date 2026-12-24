#!/usr/bin/env bash
# Tries the newest backup of one environment, so we know it can be restored before the day we need it.
#   deploy/restore-test.sh prod        <- a systemd timer runs this every month (deploy/install-backup-timer.sh)
#
# The dump goes into a PostgreSQL of its own, made for the try and deleted after it: the app and its database aren't
# touched or stopped. Then it checks that every table came back, that there are people and branches in it, and that the
# photos the database names are in the photo copy of the same backup.
# Writes RESTORE_OK or RESTORE_FAILED beside the backups («موارد الجهاز» and the dashboard read them).
set -euo pipefail
cd "$(dirname "$0")/.."
ENV="${1:?usage: deploy/restore-test.sh prod|staging}"
ROOT="backups/auto/$ENV"
IMAGE="postgres:17-alpine"   # as the db service in docker-compose.yml
BOX="quality-restore-test-$ENV"
umask 077

log() { echo "$(date '+%F %T') restore test: $*" | tee -a "$ROOT/backup.log"; }
fail() { printf '%s\n%s\n' "$(date -Iseconds)" "$1" > "$ROOT/RESTORE_FAILED"; log "FAILED: $1"; exit 1; }

[ -d "$ROOT/db" ] || { echo "no backups in $ROOT" >&2; exit 1; }
exec 9>"$ROOT/.restore-test.lock"
flock -n 9 || { echo "another try is running" >&2; exit 1; }

STAMP="$(ls -1 "$ROOT/db" | sed -nE 's/^db-([0-9]{8}-[0-9]{6})\.dump$/\1/p' | sort | tail -1)"
[ -n "$STAMP" ] || fail "no backup to try"
DUMP="$ROOT/db/db-$STAMP.dump"
MEDIA="$ROOT/media/$STAMP"

docker rm -f -v "$BOX" > /dev/null 2>&1 || true   # left by a try that was cut
trap 'docker rm -f -v "$BOX" > /dev/null 2>&1 || true' EXIT
# no network and no port: nothing can reach this copy of the data
docker run -d --name "$BOX" --network none --memory 512m -e POSTGRES_HOST_AUTH_METHOD=trust "$IMAGE" > /dev/null \
  || fail "could not start PostgreSQL for the try"
# over TCP: while the image prepares itself it answers on its socket only
for _ in $(seq 60); do docker exec "$BOX" pg_isready -q -h 127.0.0.1 -U postgres && break; sleep 1; done
docker exec "$BOX" pg_isready -q -h 127.0.0.1 -U postgres || fail "PostgreSQL for the try did not start"

docker exec -i "$BOX" pg_restore -U postgres -d postgres --no-owner --no-acl --exit-on-error < "$DUMP" \
  || fail "pg_restore of db-$STAMP.dump"

sql() { docker exec "$BOX" psql -U postgres -d postgres -At -v ON_ERROR_STOP=1 -c "$1"; }
WANT="$(docker exec -i "$BOX" pg_restore -l < "$DUMP" | grep -c ' TABLE DATA ' || true)"
GOT="$(sql "SELECT count(*) FROM pg_tables WHERE schemaname = 'public'")" || fail "reading the restored tables"
[ "$GOT" -ge "$WANT" ] || fail "only $GOT of $WANT tables came back"
PEOPLE="$(sql "SELECT count(*) FROM auth_user")" || fail "reading the people"
BRANCHES="$(sql "SELECT count(*) FROM quality_branch")" || fail "reading the branches"
[ "$PEOPLE" -gt 0 ] && [ "$BRANCHES" -gt 0 ] || fail "the restored database is empty ($PEOPLE people, $BRANCHES branches)"

[ -d "$MEDIA" ] || fail "the photos of $STAMP are missing"
# every table of photos: «quality_…photo» with an `image` column
ASK="$(sql "SELECT string_agg(format('SELECT image FROM %I', table_name), ' UNION ALL ') FROM information_schema.columns
            WHERE table_schema = 'public' AND column_name = 'image' AND table_name LIKE 'quality\_%photo'")" \
  || fail "looking for the tables of photos"
[ -n "$ASK" ] || fail "no table of photos in the restored database"
NAMED="$(sql "$ASK")" || fail "reading the photos' names"
LOST=0; PHOTOS=0
while IFS= read -r f; do
  [ -n "$f" ] || continue
  PHOTOS=$((PHOTOS + 1))
  [ -f "$MEDIA/$f" ] || LOST=$((LOST + 1))
done <<< "$NAMED"
# a photo added in the moments between the two copies may be missing from one of them, not more
[ "$LOST" -le $((PHOTOS / 100 + 2)) ] || fail "$LOST of $PHOTOS photos are not in the backup"

printf '%s\ndb-%s.dump: %s tables, %s people, %s branches, %s photos\n' \
  "$(date -Iseconds)" "$STAMP" "$GOT" "$PEOPLE" "$BRANCHES" "$PHOTOS" > "$ROOT/RESTORE_OK"
rm -f "$ROOT/RESTORE_FAILED"
log "OK db-$STAMP.dump ($GOT tables, $PEOPLE people, $BRANCHES branches, $PHOTOS photos)"
