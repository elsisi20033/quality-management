#!/usr/bin/env bash
# Copies the current data (db.sqlite3 + media/) into a Docker environment (PostgreSQL + media volume).
# The target database must be empty (fresh "up"); the SQLite file is only read, never changed.
#   deploy/sqlite-to-docker.sh staging      # rehearse on staging first
#   deploy/sqlite-to-docker.sh prod         # at the switch (stop the systemd service first)
set -euo pipefail
cd "$(dirname "$0")/.."
ENV="${1:?usage: deploy/sqlite-to-docker.sh prod|staging}"
DC=(deploy/docker.sh "$ENV")
PY=.venv/bin/python
OUT="backups/sqlite-export-$(date +%Y%m%d-%H%M%S)"
umask 077   # the export holds every account
mkdir -p "$OUT"

COUNTS='
from django.apps import apps
for m in sorted(apps.get_app_config("quality").get_models(), key=lambda m: m.__name__):
    print(m.__name__, m.objects.count())
from django.contrib.auth.models import User; print("User", User.objects.count())
'

echo "1) export from SQLite -> $OUT/data.json"
# a consistent copy first, so a running service cannot change the file mid-export
sqlite3 db.sqlite3 ".backup '$OUT/db.sqlite3'" 2>/dev/null || $PY - "$OUT/db.sqlite3" <<'EOF'
import sqlite3, sys
src = sqlite3.connect("db.sqlite3"); dst = sqlite3.connect(sys.argv[1]); src.backup(dst); dst.close()
EOF
DJANGO_DB_PATH="$OUT/db.sqlite3" $PY manage.py dumpdata --natural-foreign --natural-primary \
  -e contenttypes -e auth.permission -e sessions -e axes --output "$OUT/data.json"
DJANGO_DB_PATH="$OUT/db.sqlite3" $PY manage.py shell -c "$COUNTS" > "$OUT/counts-sqlite.txt"

echo "2) check the target is empty"
"${DC[@]}" up -d --wait web
N=$("${DC[@]}" exec -T web python manage.py shell -c "from quality.models import Evaluation, Branch; print(Evaluation.objects.count() + Branch.objects.count())" | tail -1)
[ "$N" = "0" ] || { echo "target $ENV already has data ($N rows) — stopping. (fresh start: deploy/docker.sh $ENV down -v)" >&2; exit 1; }

echo "3) load into PostgreSQL"
"${DC[@]}" exec -T web python manage.py loaddata --format=json - < "$OUT/data.json"

echo "4) copy photos into the media volume"
tar -C media -cf - . | "${DC[@]}" exec -T web sh -c 'tar -C /data/media -xf - && chmod -R u+rwX,go+rX /data/media'

echo "5) compare row counts"
"${DC[@]}" exec -T web python manage.py shell -c "$COUNTS" > "$OUT/counts-$ENV.txt"
if diff "$OUT/counts-sqlite.txt" "$OUT/counts-$ENV.txt"; then
  echo "OK — same row counts:"; cat "$OUT/counts-$ENV.txt"
  rm -f "$OUT/data.json" "$OUT/db.sqlite3"   # it is all in PostgreSQL now, and db.sqlite3 is still in its place
else
  echo "row counts differ (see above)" >&2; exit 1
fi
