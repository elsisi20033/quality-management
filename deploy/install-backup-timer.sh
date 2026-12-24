#!/usr/bin/env bash
# Turns on the backup every 6 hours (deploy/backup.sh) and the monthly try of restoring it (deploy/restore-test.sh), as
# systemd user timers. No sudo needed. Run it again after a change in the .timer files.
#   deploy/install-backup-timer.sh            -> prod
#   deploy/install-backup-timer.sh prod staging
# Check:  systemctl --user list-timers 'quality-backup@*'      Logs: journalctl --user -u quality-backup@prod
# Run one now:  systemctl --user start quality-backup@prod      Off: systemctl --user disable --now quality-backup@prod.timer
# Try restoring now:  systemctl --user start quality-restore-test@prod
set -euo pipefail
APP="$(cd "$(dirname "$0")/.." && pwd)"
[ "$APP" = "$HOME/quality-app" ] || echo "note: the units expect the app in ~/quality-app (this is $APP)" >&2
chmod +x "$APP/deploy/backup.sh" "$APP/deploy/restore.sh" "$APP/deploy/restore-test.sh" "$APP/deploy/setup-gdrive.sh" "$APP/deploy/gdrive-relink.sh"
mkdir -p "$HOME/.config/systemd/user"
for UNIT in quality-backup@.service quality-backup@.timer quality-restore-test@.service quality-restore-test@.timer; do
  ln -sf "$APP/deploy/$UNIT" "$HOME/.config/systemd/user/$UNIT"
done
loginctl show-user "$USER" -p Linger | grep -q yes || loginctl enable-linger "$USER"
systemctl --user daemon-reload
for ENV in "${@:-prod}"; do
  systemctl --user enable "quality-backup@$ENV.timer" "quality-restore-test@$ENV.timer"
  systemctl --user restart "quality-backup@$ENV.timer" "quality-restore-test@$ENV.timer"   # takes a changed time
done
systemctl --user list-timers 'quality-*'
