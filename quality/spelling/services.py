"""Asking the AI services. The first one of the settings is asked; when it is late, busy or its free limit ran out, the
other one is. A service whose limit ran out is left alone for some minutes («rest_minutes»)."""
import json
import logging
import threading
import time
import urllib.error
import urllib.request

from ..models import SpellingSettings
from . import asking, secret

log = logging.getLogger(__name__)

# service: (address, how much the model thinks: enough to find «بعد» / «بعدم», no more, for speed)
ADDRESS = {
    SpellingSettings.GEMINI: ("https://generativelanguage.googleapis.com/v1beta/openai/chat/completions", "low"),
    SpellingSettings.GROQ: ("https://api.groq.com/openai/v1/chat/completions", "medium"),
}
# a service can take many seconds, and a waiting request keeps one of the worker's few threads: never all of them
_asking = threading.BoundedSemaphore(2)
_resting = {}   # service: till when it isn't asked (each worker of the server keeps its own)


class Unavailable(Exception):
    """A service gave no usable answer. `limit`: because its limit ran out. The text says why, without the key."""

    def __init__(self, why, limit=False):
        super().__init__(why)
        self.limit = limit


def ask_one(s, service, text):
    """(corrected text, questions) from one service, or Unavailable."""
    key = secret.unlock(getattr(s, f"{service}_key"))
    if not key:
        raise Unavailable("مفيش مفتاح محفوظ")
    address, thinking = ADDRESS[service]
    body = {"model": getattr(s, f"{service}_model"), "messages": asking.messages(text),
            "response_format": {"type": "json_object"}, "reasoning_effort": thinking}
    request = urllib.request.Request(address, json.dumps(body).encode(), {
        "Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": "quality-app"})
    try:
        with urllib.request.urlopen(request, timeout=s.wait_seconds) as answer:
            return asking.read(json.load(answer)["choices"][0]["message"]["content"])
    except urllib.error.HTTPError as e:
        reasons = {400: "المفتاح أو اسم الموديل مش صح", 401: "المفتاح مش صح", 403: "المفتاح مش مسموح له",
                   404: "اسم الموديل مش صح", 429: "الحد المجاني خلص دلوقتي", 503: "الخدمة مشغولة دلوقتي"}
        raise Unavailable(reasons.get(e.code, f"الخدمة ردت بخطأ {e.code}"), limit=e.code == 429) from None
    except (TimeoutError, urllib.error.URLError, OSError):
        raise Unavailable("الخدمة ماردتش في الوقت") from None
    except (ValueError, KeyError, IndexError, TypeError):
        raise Unavailable("رد الخدمة مش مفهوم") from None


def order(s):
    """The services that have a key, the first of the settings first."""
    return sorted((k for k in ADDRESS if getattr(s, f"{k}_key")), key=lambda k: k != s.first)


def ask(s, text):
    """(corrected text, questions) from the first service that answers, or None when none did, or too many people are
    being answered right now."""
    if not _asking.acquire(timeout=s.wait_seconds):
        return None
    try:
        return _first_answer(s, text)
    finally:
        _asking.release()


def _first_answer(s, text):
    for service in order(s):
        if _resting.get(service, 0) > time.monotonic():
            continue
        try:
            return ask_one(s, service, text)
        except Unavailable as e:
            log.info("spelling: %s: %s", service, e)
            if e.limit:
                _resting[service] = time.monotonic() + s.rest_minutes * 60
    return None


def wake():
    """Every service may be asked again (after its key or the settings changed)."""
    _resting.clear()
