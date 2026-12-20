#!/usr/bin/env bash
# Run the app on the internal network (LAN). Usage: ./run-lan.sh [port]
set -euo pipefail
cd "$(dirname "$0")"
PORT="${1:-8000}"
LAN_IP="$(ip -4 -o addr show scope global | awk '$2 !~ /^(docker|br-|tailscale|veth)/ {split($4,a,"/"); print a[1]; exit}')"

# persistent secret key (not in git)
[ -f .secret-key ] || { python3 -c "import secrets;print(secrets.token_urlsafe(50))" > .secret-key; chmod 600 .secret-key; }

export DJANGO_SECRET_KEY="$(cat .secret-key)"
export DJANGO_DEBUG=0
export DJANGO_ALLOWED_HOSTS="localhost,127.0.0.1,${LAN_IP},$(hostname),$(hostname).local"

echo "Open from the network: http://${LAN_IP}:${PORT}/"
# --insecure lets runserver serve admin CSS/JS while DEBUG=0 (fine for an internal pilot)
exec .venv/bin/python manage.py runserver "0.0.0.0:${PORT}" --insecure --noreload
