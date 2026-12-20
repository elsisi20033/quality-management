#!/usr/bin/env bash
# Turns on the nightly backup (deploy/backup.sh) as a systemd user timer. No sudo needed.
#   deploy/install-backup-timer.sh            -> prod
#   deploy/install-backup-timer.sh prod staging
# Check:  systemctl --user list-timers 'quality-backup@*'      Logs: journalctl --user -u quality-backup@prod
# Run one now:  systemctl --user start quality-backup@prod      Off: systemctl --user disable --now quality-backup@prod.timer
set -euo pipefail
APP="$(cd "$(dirname "$0")/.." && pwd)"
[ "$APP" = "$HOME/quality-app" ] || echo "note: the units expect the app in ~/quality-app (this is $APP)" >&2
chmod +x "$APP/deploy/backup.sh" "$APP/deploy/restore.sh" "$APP/deploy/setup-gdrive.sh" "$APP/deploy/gdrive-relink.sh"
mkdir -p "$HOME/.config/systemd/user"
ln -sf "$APP/deploy/quality-backup@.service" "$HOME/.config/systemd/user/quality-backup@.service"
ln -sf "$APP/deploy/quality-backup@.timer" "$HOME/.config/systemd/user/quality-backup@.timer"
loginctl show-user "$USER" -p Linger | grep -q yes || loginctl enable-linger "$USER"
systemctl --user daemon-reload
for ENV in "${@:-prod}"; do
  systemctl --user enable --now "quality-backup@$ENV.timer"
done
systemctl --user list-timers 'quality-backup@*'
