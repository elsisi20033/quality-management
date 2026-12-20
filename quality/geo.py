"""Which country an IP address is from (for «سجل الدخول»), looked up on this server, without sending the address
anywhere.

The data is DB-IP's free «IP to Country Lite» database (CC BY 4.0, https://db-ip.com), one file of ~7 MB. The app
downloads it by itself the first time it is needed and again when it is over 35 days old (DB-IP publishes a new one
every month), in the background: until it is there, the page just shows the address without a country.
- GEOIP_DB: where the file is kept (default: geo/dbip-country-lite.mmdb next to manage.py, or /data/geo in Docker).
- GEOIP_DOWNLOAD=0: never download (e.g. a server with no internet); put the file there yourself.
"""
import datetime
import functools
import gettext
import gzip
import ipaddress
import logging
import os
import shutil
import threading
import time
import urllib.request
from pathlib import Path

from django.conf import settings

log = logging.getLogger(__name__)

URL = "https://download.db-ip.com/free/dbip-country-lite-{:%Y-%m}.mmdb.gz"
MAX_AGE = 35 * 86400      # re-download after this many seconds
RETRY = 6 * 3600          # after a failed download, wait this long before trying again
ATTRIBUTION = ("IP Geolocation by DB-IP", "https://db-ip.com")

_state = {"reader": None, "mtime": None, "tried": 0.0}
_lock = threading.Lock()


def db_path():
    p = os.environ.get("GEOIP_DB") or getattr(settings, "GEOIP_DB", None)
    if p:
        return Path(p)
    if Path("/data").is_dir() and os.access("/data", os.W_OK):
        return Path("/data/geo/dbip-country-lite.mmdb")
    return Path(settings.BASE_DIR) / "geo" / "dbip-country-lite.mmdb"


# ── download ────────────────────────────────────────────────────────────────────────────────────────────────────

def download(path=None, timeout=60):
    """Fetch this month's file (or last month's, early in a month before the new one is out). True when done."""
    path = Path(path or db_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    today = datetime.date.today()
    last_month = today.replace(day=1) - datetime.timedelta(days=1)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.part")
    for month in (today, last_month):
        try:
            req = urllib.request.Request(URL.format(month), headers={"User-Agent": "quality-app"})
            with urllib.request.urlopen(req, timeout=timeout) as r, gzip.GzipFile(fileobj=r) as gz, \
                    open(tmp, "wb") as out:
                shutil.copyfileobj(gz, out)
            import maxminddb
            maxminddb.open_database(str(tmp)).close()      # a broken file never replaces a good one
            os.replace(tmp, path)
            return True
        except Exception as e:                              # noqa: BLE001 — any failure: try the next month / later
            log.info("GeoIP download %s failed: %s", URL.format(month), e)
            tmp.unlink(missing_ok=True)
    return False


def _refresh_in_background(path):
    if os.environ.get("GEOIP_DOWNLOAD", "1") == "0" or not getattr(settings, "GEOIP_DOWNLOAD", True):
        return
    now = time.time()
    if now - _state["tried"] < RETRY:
        return
    _state["tried"] = now
    marker = path.with_name(f".{path.name}.trying")      # one try at a time across the gunicorn workers
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if marker.exists() and now - marker.stat().st_mtime < RETRY:
            return
        marker.touch()
    except OSError:
        return
    threading.Thread(target=download, args=(path,), daemon=True, name="geoip-download").start()


# ── lookup ──────────────────────────────────────────────────────────────────────────────────────────────────────

def _reader():
    path = db_path()
    try:
        mtime = path.stat().st_mtime
    except OSError:
        mtime = None
    if mtime is None or time.time() - mtime > MAX_AGE:
        _refresh_in_background(path)
    if mtime is None:
        return None
    with _lock:
        if _state["mtime"] != mtime:
            try:
                import maxminddb
                old, _state["reader"] = _state["reader"], maxminddb.open_database(str(path))
                _state["mtime"] = mtime
                _lookup.cache_clear()
                if old is not None:
                    old.close()
            except Exception as e:                          # noqa: BLE001 — a bad file: no countries, not an error page
                log.warning("GeoIP database %s can't be read: %s", path, e)
                _state["reader"], _state["mtime"] = None, mtime
        return _state["reader"]


@functools.lru_cache(maxsize=1)
def _arabic():
    try:
        import pycountry
        return gettext.translation("iso3166-1", pycountry.LOCALES_DIR, languages=["ar"])
    except Exception:                                       # noqa: BLE001
        return gettext.NullTranslations()


def _strip_marks(text):
    return "".join(ch for ch in text if not ("ً" <= ch <= "ْ"))


@functools.lru_cache(maxsize=64)
def country_name(code):
    """The country's name in Arabic (English when there's no Arabic name)."""
    try:
        import pycountry
        c = pycountry.countries.get(alpha_2=code)
    except Exception:                                       # noqa: BLE001
        c = None
    if c is None:
        return code
    return _strip_marks(_arabic().gettext(c.name))


def flag(code):
    return "".join(chr(0x1F1E6 + ord(ch) - ord("A")) for ch in code) if len(code) == 2 and code.isalpha() else ""


@functools.lru_cache(maxsize=4096)
def _lookup(ip):
    reader = _state["reader"]
    if reader is None:
        return None
    try:
        rec = reader.get(ip) or {}
    except Exception:                                       # noqa: BLE001
        return None
    c = rec.get("country") or rec.get("registered_country") or {}
    code = (c.get("iso_code") or "").upper()
    if not code:
        return None
    return {"code": code, "name": country_name(code), "flag": flag(code)}


LOCAL = {"code": "", "name": "شبكة داخلية", "flag": "🏠"}


def country(ip):
    """{'code': 'EG', 'name': 'مصر', 'flag': '🇪🇬'} for the address; «شبكة داخلية» for a private / local one;
    None when it isn't known (no database yet, or not in it)."""
    if not ip:
        return None
    try:
        addr = ipaddress.ip_address(ip.strip())
    except ValueError:
        return None
    if not addr.is_global:
        return LOCAL
    if _reader() is None:
        return None
    return _lookup(str(addr))


def label(ip):
    c = country(ip)
    return f"{c['flag']} {c['name']}".strip() if c else ""
