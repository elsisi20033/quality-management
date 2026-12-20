"""Disks, and the size of the photos / backups folders and of the database."""
import os
from pathlib import Path

from django.conf import settings
from django.db import connection

from .machine import level, log

# ---------------------------------------------------------------- disks and folders

def backups_dir():
    d = os.environ.get("MONITOR_BACKUPS_DIR")
    if d:
        return Path(d)
    return Path("/data/backups") if Path("/data/backups").is_dir() else Path(settings.BASE_DIR) / "backups"


def disk(path):
    try:
        s = os.statvfs(path)
    except OSError:
        return None
    total, free = s.f_blocks * s.f_frsize, s.f_bavail * s.f_frsize
    used = total - s.f_bfree * s.f_frsize
    if not total:
        return None
    pct = round(100 * used / (used + free), 1) if used + free else 0
    return {"total": total, "used": used, "free": free, "pct": pct, "key": (s.f_blocks, s.f_frsize, s.f_files)}


def disks():
    """The disks the app writes to (one entry per disk, even when several folders share it)."""
    places = [("الصور", settings.MEDIA_ROOT), ("النسخ الاحتياطية", backups_dir()), ("قرص النظام", "/")]
    if connection.vendor == "sqlite":
        places.insert(0, ("قاعدة البيانات", Path(settings.DATABASES["default"]["NAME"]).parent))
    out = []
    for label, path in places:
        d = disk(path)
        if d is None:
            continue
        same = next((o for o in out if o["key"] == d["key"]), None)
        if same:
            same["labels"].append(label)
        else:
            out.append({**d, "labels": [label], "level": level("disk", d["pct"])})
    return out


def folder_size(path):
    """Bytes on disk under `path` (a hard-linked file counted once, as backups of unchanged photos are);
    None if it can't be read at all."""
    path = str(path)
    if not os.path.isdir(path):
        return None
    seen, total, ok = set(), 0, False
    for root, dirs, files in os.walk(path, onerror=lambda e: None):
        ok = True
        for name in files:
            try:
                st = os.lstat(os.path.join(root, name))
            except OSError:
                continue
            if st.st_nlink > 1:
                if (st.st_dev, st.st_ino) in seen:
                    continue
                seen.add((st.st_dev, st.st_ino))
            total += st.st_blocks * 512
    return total if ok else None


def db_size():
    try:
        if connection.vendor == "postgresql":
            with connection.cursor() as c:
                c.execute("SELECT pg_database_size(current_database())")
                return c.fetchone()[0]
        if connection.vendor == "sqlite":
            return os.path.getsize(settings.DATABASES["default"]["NAME"])
    except Exception:
        log.exception("db size")
    return None


def sizes():
    return {"db_bytes": db_size(), "media_bytes": folder_size(settings.MEDIA_ROOT),
            "backups_bytes": folder_size(backups_dir())}
