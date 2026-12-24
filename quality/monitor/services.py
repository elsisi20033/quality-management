"""Whether each service answers (the app, the database, the Claude link, nginx), the backups made and the Google
Drive copy's status."""
import datetime
import glob
import os
import socket
import time
from pathlib import Path

from django.db import connection
from django.utils.timesince import timesince

from .machine import _read, level
from .storage import backups_dir

# ---------------------------------------------------------------- services and backups

def _services():
    """Other containers to check: MONITOR_SERVICES="host:port=label,…"; in Docker, the MCP server and nginx."""
    raw = os.environ.get("MONITOR_SERVICES")
    if raw is None:
        raw = "mcp:8001=الربط مع Claude (MCP),nginx:80=البوابة (nginx)" if os.path.exists("/.dockerenv") else ""
    out = []
    for part in raw.split(","):
        addr, _, label = part.strip().partition("=")
        host, _, port = addr.partition(":")
        if host and port.isdigit():
            out.append((label or addr, host, int(port)))
    return out


def _clock():
    """The service of the timed work (quality/clock.py). Without it the pages do that work: late, not lost."""
    from .. import clock
    at, name = clock.last_beat(), "المهام التلقائية"
    if clock.running():
        return {"name": name, "ok": True, "detail": "شغّالة كل دقيقة"}
    detail = f"واقفة من {timesince(at)}" if at else "مش شغّالة لوحدها"
    return {"name": name, "ok": False, "level": "mid", "detail": detail + "، بتشتغل لما حد يفتح صفحة"}


def services():
    out = [{"name": "التطبيق (web)", "ok": True, "detail": "شغّال"}]
    t = time.monotonic()
    try:
        with connection.cursor() as c:
            c.execute("SELECT 1")
        ms = round((time.monotonic() - t) * 1000)
        lv = level("db_ms", ms)
        out.append({"name": "قاعدة البيانات", "ok": True, "level": lv, "detail": f"بترد في {ms} ms"})
    except Exception as e:
        out.append({"name": "قاعدة البيانات", "ok": False, "detail": str(e)[:120]})
    for label, host, port in _services():
        t = time.monotonic()
        try:
            socket.create_connection((host, port), timeout=1.5).close()
            out.append({"name": label, "ok": True, "detail": f"بترد ({round((time.monotonic() - t) * 1000)} ms)"})
        except OSError:
            out.append({"name": label, "ok": False, "detail": "مش بترد"})
    out.append(_clock())
    for s in out:
        s.setdefault("level", "good" if s["ok"] else "bad")
    return out


def _restore_test(d, now):
    """The last monthly try of restoring a backup (RESTORE_OK / RESTORE_FAILED written by deploy/restore-test.sh), or
    None if there was none yet."""
    for name, failed in (("RESTORE_FAILED", True), ("RESTORE_OK", False)):   # a good try removes the failed one
        path = d / name
        if path.exists():
            at = path.stat().st_mtime
            lines = (_read(path, "") or "").splitlines()
            return {"level": "bad" if failed else level("restore_test", (now - at) / 86400), "failed": failed,
                    "when": datetime.datetime.fromtimestamp(at, datetime.timezone.utc),
                    "text": (lines[1] if len(lines) > 1 else "")[:160]}
    return None


def _drive_status(d, now):
    """The Google Drive copy of one environment (DRIVE_OK / DRIVE_FAILED written by deploy/backup.sh), or None if it is off."""
    def mtime(p):
        try:
            return p.stat().st_mtime
        except OSError:
            return None
    ok_at, bad_at = mtime(d / "DRIVE_OK"), mtime(d / "DRIVE_FAILED")
    if ok_at is None and bad_at is None:
        return None
    # DRIVE_LINK_EXPIRES (deploy/gdrive-relink.sh): when Google ends the sign-in (apps in "Testing": 7 days)
    expires = None
    raw = (_read(d / "DRIVE_LINK_EXPIRES", "") or "").strip()
    if raw:
        try:
            expires = datetime.datetime.fromisoformat(raw.splitlines()[0])
            if expires.tzinfo is None:
                expires = expires.replace(tzinfo=datetime.timezone.utc)
        except ValueError:
            expires = None
    left = expires.timestamp() - now if expires else None
    link = None if left is None else "bad" if left <= 0 else "mid" if left < 2 * 86400 else "good"
    if bad_at is not None and (ok_at is None or bad_at > ok_at):
        lines = (_read(d / "DRIVE_FAILED", "") or "").splitlines()
        return {"level": "bad", "when": datetime.datetime.fromtimestamp(bad_at, datetime.timezone.utc),
                "failed": True, "text": (lines[1] if len(lines) > 1 else "")[:160], "expires": expires, "link": link}
    age = now - ok_at
    lv = level("backup", age / 3600)
    if link in ("mid", "bad") and lv == "good":
        lv = link
    return {"level": lv, "when": datetime.datetime.fromtimestamp(ok_at, datetime.timezone.utc), "failed": False,
            "text": "", "expires": expires, "link": link}


def drive_alerts(now=None):
    """For the dashboard: Google Drive copies that failed, or whose sign-in ends within 2 days."""
    now = now or time.time()
    out = []
    for b in backups()["auto"]:
        dr = b.get("drive")
        if not dr:
            continue
        if dr["failed"]:
            out.append({"env": b["env"], "level": "bad", "text": "رفع النسخة على جوجل درايف فشل"})
        elif dr["link"] == "bad":
            out.append({"env": b["env"], "level": "bad", "text": "ربط جوجل درايف خلص، محتاج تسجيل دخول تاني"})
        elif dr["link"] == "mid":
            out.append({"env": b["env"], "level": "mid", "text": "ربط جوجل درايف هيخلص قريب، محتاج تسجيل دخول تاني",
                        "expires": dr["expires"]})
    return out


def backup_alerts():
    """For the dashboard: automatic backups that are late or never worked, or a folder the app can't open (then nobody
    would know that they stopped). Outside Docker with no folder there is nothing to follow."""
    seen = backups()
    followed = bool(os.environ.get("MONITOR_BACKUPS_DIR") or os.path.exists("/.dockerenv"))
    if not seen["readable"]:
        text = "البرنامج مش قادر يفتح فولدر النسخ، فمش عارفين آخر نسخة نجحت ولا لأ"
        return [{"level": "bad", "text": text}] if followed else []
    if followed and not seen["auto"]:
        return [{"level": "bad", "text": "مفيش ولا نسخة تلقائية اتعملت لسه"}]
    out = []
    for b in seen["auto"]:
        if b["level"] in ("mid", "bad"):
            text = f"آخر نسخة ({b['env']}) من" if b["when"] else f"{b['env']}: {b['text']}"
            out.append({"level": b["level"], "text": text, "when": b["when"]})
        tried = b.get("restore")
        if tried and tried["level"] in ("mid", "bad"):
            text = "تجربة استرجاع النسخة فشلت" if tried["failed"] else "آخر تجربة استرجاع للنسخة"
            out.append({"level": tried["level"], "text": f"{text} ({b['env']}) من", "when": tried["when"]})
    return out


def last_backups():
    """`backups()`, for a part of the app that can't open their folder (the Claude link runs in its own container, on
    purpose without it): then as the app's last reading saw them, with when that was (`read_at`)."""
    from ..models import ResourceSample
    seen = backups()
    if seen["readable"]:
        return seen
    row = ResourceSample.objects.filter(backups__isnull=False).order_by("-at").first()
    return {**row.backups, "read_at": row.at} if row else seen


def backups():
    """The automatic backups (deploy/backup.sh): per environment its last good run; plus the newest manual dump."""
    root = backups_dir()
    now = time.time()
    envs = []
    for d in sorted(glob.glob(str(root / "auto" / "*"))):
        ok = Path(d) / "LAST_OK"
        try:
            age = now - ok.stat().st_mtime
        except OSError:
            envs.append({"env": os.path.basename(d), "when": None, "level": "bad", "text": "مفيش نسخة ناجحة لسه"})
            continue
        envs.append({"env": os.path.basename(d),
                     "when": datetime.datetime.fromtimestamp(ok.stat().st_mtime, datetime.timezone.utc),
                     "level": level("backup", age / 3600),
                     "text": (_read(ok, "") or "").splitlines()[0][:120] if _read(ok) else "",
                     "drive": _drive_status(Path(d), now), "restore": _restore_test(Path(d), now)})
    dumps = sorted(glob.glob(str(root / "*.dump")), key=os.path.getmtime)
    last_dump = None
    if dumps:
        last_dump = {"name": os.path.basename(dumps[-1]),
                     "when": datetime.datetime.fromtimestamp(os.path.getmtime(dumps[-1]), datetime.timezone.utc)}
    return {"readable": os.access(root, os.R_OK | os.X_OK), "dir": str(root), "auto": envs, "last_dump": last_dump}
