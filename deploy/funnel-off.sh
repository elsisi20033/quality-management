#!/usr/bin/env bash
# Takes the app (and its /mcp) off the internet. LAN access keeps working.
set -euo pipefail
for PORT in 443 8443; do tailscale funnel --https="$PORT" off || true; done
tailscale funnel status
