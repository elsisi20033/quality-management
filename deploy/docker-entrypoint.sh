#!/bin/sh
# Container entrypoint. "web" = Django (runs migrations first), "mcp" = remote MCP, "clock" = the timed work, anything else is run as-is.
set -e
cd /app
case "${1:-web}" in
  web)
    # photos nginx can't read answer 403: open up any folder / file that was written locked (a restore from a
    # umask-077 backup, an older upload); only the ones that need it are touched
    find /data/media \( -type d ! -perm -0755 -o -type f ! -perm -0644 \) -exec chmod u+rwX,go+rX {} + 2>/dev/null \
      || echo "warning: some photos under /data/media could not be made readable" >&2
    python manage.py migrate --noinput
    # the «updating» page nginx shows while this container is stopped, next time (quality/updating.py)
    python manage.py write_updating_page || echo "warning: the updating page was not written" >&2
    exec gunicorn config.wsgi:application --config deploy/gunicorn.conf.py
    ;;
  mcp)
    exec uvicorn --app-dir mcp_server remote:app --host 0.0.0.0 --port 8001 --workers 1 \
      --no-server-header --proxy-headers --forwarded-allow-ips '*'
    ;;
  clock)
    exec python manage.py run_clock
    ;;
  *)
    exec "$@"
    ;;
esac
