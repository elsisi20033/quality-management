"""«موارد الجهاز»: the server's CPU, memory, disks, temperature, services and backups, sampled in the background,
kept for a few days and shown as charts and alerts. One file per part:

- machine.py: reading the CPU, memory, load, temperature and power, and the levels (good / mid / bad)
- storage.py: disks, folder and database sizes
- services.py: whether the app, the database, the Claude link and nginx answer, the backups and the Google
  Drive copy
- recorder.py: taking a sample every few minutes in the background
- page.py: the numbers now, the alerts, the charts and the page itself

Everything is imported here, so the rest of the app keeps writing `monitor.alerts()`."""
from .machine import (
    log, INTERVAL, KEEP_HOURS, SIZES_EVERY, limits, LEVEL_RANK, LEVEL_TEXT, level, worst, _read, cpu_counters,
    cpu_between, cpu_now, cores, loadavg, meminfo, uptime, temperature, power, container_memory,
)
from .storage import backups_dir, disk, disks, folder_size, db_size, sizes
from .services import _services, services, _drive_status, drive_alerts, backup_alerts, last_backups, backups
from .recorder import SIZED, record, latest_sizes, _lock, _loop, _started, start
from .page import snapshot, alerts, SERIES, RANGES, history, line_chart, server
