#!/usr/bin/env bash
# Publishes the app on the internet through Tailscale Funnel.
#   https://<host>/       -> Django app (gunicorn :8000)       main link (no port)
#   https://<host>/mcp    -> remote MCP for Claude (uvicorn :8001); Claude connectors only accept port 443
#   https://<host>:8443/  -> same app, kept so older links / QR / bit.ly keep working
# Port 443 used to serve another tailnet-only service (localhost:9119); it now lives on :4443 (tailnet only).
#
# Docker (deploy/docker.sh prod): nginx on :8000 already routes /mcp, so run:  deploy/funnel-on.sh --docker
set -euo pipefail
MCP_TARGET=http://127.0.0.1:8001/mcp
[ "${1:-}" = "--docker" ] && MCP_TARGET=http://127.0.0.1:8000/mcp
for PORT in 443 8443; do
  tailscale funnel --bg --https="$PORT" http://127.0.0.1:8000
  tailscale funnel --bg --https="$PORT" --set-path /mcp "$MCP_TARGET"
done
tailscale funnel status
