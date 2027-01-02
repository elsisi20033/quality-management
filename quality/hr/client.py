"""Asking the HR system's API. Read only: every request is a GET with the key saved in the settings."""
import json
import urllib.error
import urllib.request
from urllib.parse import urlencode

from ..push import _NoRedirect   # the key must not follow a redirect to another address
from ..spelling import secret

PAGE = 500          # the most rows the HR system gives in one answer
MOST_PAGES = 100    # never ask for ever

_open = urllib.request.build_opener(_NoRedirect).open


class HrError(Exception):
    """The HR system gave no usable answer. The text says why, in Arabic, without the key."""


class NotAllowed(HrError):
    """The key's user may not see this part of the HR system."""


WHY = {401: "المفتاح مش صح أو موقوف", 404: "العنوان مش بتاع سيستم الـHR"}


def get(settings, path, **params):
    """One answer of the HR system, read from JSON."""
    key = secret.unlock(settings.api_key)
    if not settings.address or not key:
        raise HrError("العنوان أو المفتاح ناقص")
    url = f"{settings.address.rstrip('/')}/api/v1/{path}?{urlencode(params)}"
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}", "User-Agent": "quality-app"})
    try:
        with _open(request, timeout=settings.wait_seconds) as answer:
            return json.load(answer)
    except urllib.error.HTTPError as e:
        if e.code == 403:
            raise NotAllowed("صاحب المفتاح مالوش صلاحية يشوف الموظفين") from None
        raise HrError(WHY.get(e.code, f"سيستم الـHR رد بخطأ {e.code}")) from None
    except ValueError:
        raise HrError("رد سيستم الـHR مش مفهوم") from None
    except OSError:   # no connection, or too slow
        raise HrError("سيستم الـHR مابيردش") from None


def get_all(settings, path, **params):
    """Every row of a list, however many answers it takes."""
    rows = []
    for page in range(MOST_PAGES):
        answer = get(settings, path, **params, limit=PAGE, offset=page * PAGE)
        try:
            rows += answer["results"]
            if len(rows) >= answer["count"] or not answer["results"]:
                return rows
        except (KeyError, TypeError):
            raise HrError("رد سيستم الـHR مش مفهوم") from None
    raise HrError("بيانات الـHR أكتر من المتوقع")
