#!/usr/bin/env bash
# Installs/updates the app as a user service that starts at boot (no sudo needed; uses systemd "linger").
set -euo pipefail
APP="$(cd "$(dirname "$0")/.." && pwd)"
cd "$APP"
LAN_IP="$(ip -4 -o addr show scope global | awk '$2 !~ /^(docker|br-|tailscale|veth)/ {split($4,a,"/"); print a[1]; exit}')"
TS_NAME="$(tailscale status --json 2>/dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))' 2>/dev/null || true)"
FUNNEL_PORT="${FUNNEL_PORT:-8443}"

[ -f .secret-key ] || { python3 -c "import secrets;print(secrets.token_urlsafe(50))" > .secret-key; chmod 600 .secret-key; }

if [ ! -f .env ] || [ "${REWRITE_ENV:-0}" = "1" ]; then
  HOSTS="localhost,127.0.0.1,${LAN_IP},$(hostname),$(hostname).local"
  ORIGINS=""
  PUBLIC=""
  if [ -n "$TS_NAME" ]; then
    HOSTS="$HOSTS,$TS_NAME"
    ORIGINS="https://${TS_NAME}:${FUNNEL_PORT},https://${TS_NAME}"
    PUBLIC="$TS_NAME"
  fi
  umask 077
  cat > .env <<ENV
DJANGO_SECRET_KEY=$(cat .secret-key)
DJANGO_DEBUG=0
DJANGO_ALLOWED_HOSTS=$HOSTS
DJANGO_CSRF_TRUSTED_ORIGINS=$ORIGINS
DJANGO_PUBLIC_HOSTS=$PUBLIC
APP_BIND=0.0.0.0:8000
ENV
  echo "wrote .env"
fi

mkdir -p "$HOME/.config/systemd/user"
ln -sf "$APP/deploy/quality-app.service" "$HOME/.config/systemd/user/quality-app.service"
ln -sf "$APP/deploy/quality-mcp.service" "$HOME/.config/systemd/user/quality-mcp.service"
loginctl show-user "$USER" -p Linger | grep -q yes || loginctl enable-linger "$USER"
systemctl --user daemon-reload
systemctl --user enable quality-app.service quality-mcp.service
systemctl --user restart quality-app.service quality-mcp.service
sleep 2
systemctl --user --no-pager --lines=5 status quality-app.service || true
echo
echo "LAN:    http://${LAN_IP}:8000/"
[ -n "$TS_NAME" ] && echo "Funnel: https://${TS_NAME}:${FUNNEL_PORT}/   (after running deploy/funnel-on.sh)"
