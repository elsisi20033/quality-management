"""The API's base: errors, answering in JSON, checking the key (or the Claude sign-in) and reading the query string."""
import datetime
from decimal import Decimal
from functools import wraps

from django.contrib.auth.decorators import login_not_required
from django.db.models import Q
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from ..dates import day_of
from ..models import (
    LOCATION_TYPES,
    REPORT_LABELS,
    ApiToken,
    Evaluation,
)
from .limit import count_use

TYPE_LABELS = dict(LOCATION_TYPES)


MAX_LIMIT = 500


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status, self.message = status, message


def _jsonable(o):
    if isinstance(o, Decimal):
        return float(o)
    if isinstance(o, (datetime.date, datetime.datetime, datetime.time)):
        return o.isoformat()
    if isinstance(o, datetime.timedelta):
        return int(o.total_seconds())   # seconds
    if isinstance(o, (set, frozenset, tuple)):
        return list(o)
    if hasattr(o, "__fspath__"):
        return str(o)
    raise TypeError(type(o).__name__)


def _json(data, status=200):
    return JsonResponse(data, status=status, safe=False,
                        json_dumps_params={"ensure_ascii": False, "default": _jsonable})


def _token(request):
    auth = request.headers.get("Authorization", "")
    key = auth[7:].strip() if auth.lower().startswith("bearer ") else request.headers.get("X-Api-Key", "").strip()
    if not key:
        raise ApiError(401, "missing API key: send 'Authorization: Bearer <key>'")
    tok = ApiToken.objects.select_related("user__profile").filter(key_hash=ApiToken.hash(key), active=True).first()
    if not tok:
        raise ApiError(401, "invalid or revoked API key")
    from ..permissions import can_mcp
    if not tok.user or not can_mcp(tok.user):
        raise ApiError(401, "this key's user is stopped or may no longer connect (MCP / API permission)")
    if not count_use(tok):
        raise ApiError(429, "too many requests with this key in one minute: wait a minute and go on slower")
    return tok


def endpoint(view):
    """GET-only, token-authenticated, JSON errors, outside the session login wall."""
    @login_not_required
    @csrf_exempt
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        try:
            if request.method not in ("GET", "HEAD"):
                raise ApiError(405, "read-only API: only GET is allowed")
            request.api_token = _token(request)
            request.api_user = request.api_token.user
            return view(request, *args, **kwargs)
        except ApiError as e:
            resp = _json({"error": e.message}, e.status)
            if e.status == 401:
                resp["WWW-Authenticate"] = 'Bearer realm="quality-api"'
            if e.status == 429:
                resp["Retry-After"] = "60"
            return resp
    return wrapped


def _report_types(user):
    """The report types shown to this user (all of them for whoever opens their settings)."""
    from ..models import report_types
    from ..permissions import can, sees_report
    every = can(user, "rtypes.view")
    return [{"key": k, "name": t.name, "mode": t.mode, "period": t.period, "seen_by": t.audience, "active": t.active}
            for k, t in report_types().items() if every or sees_report(user, t)]


# ---------------------------------------------------------------- data (shared by the key API and remote MCP)
# Every function takes `bqs`: the branches the caller may see (all for API keys, the user's own for MCP).

def _as_date(v, name):
    if v in (None, ""):
        return None
    if isinstance(v, datetime.date):
        return v
    day = day_of(str(v))
    if day is None:
        raise ApiError(400, f"'{name}' must be a date like 2026-11-30 (from the year 2000 on)")
    return day


def _as_int(v, name):
    if v in (None, ""):
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        raise ApiError(400, f"'{name}' must be a whole number")


def _report(value):
    value = value or "quality"
    if value not in REPORT_LABELS:
        raise ApiError(400, "'report' must be one of: " + ", ".join(REPORT_LABELS))
    return value


def _reports(bqs, user=None, base=None):
    """Reports the caller may read. user None (inside the server): every report on `bqs` and every branch visit;
    a user (API key owner or remote MCP): exactly what they may open in the app (visits by person, the rest by
    branch)."""
    from ..permissions import scope_reports
    base = Evaluation.objects.all() if base is None else base
    if user is None:
        from ..permissions import chain_kinds
        return base.filter(Q(branch__in=bqs) | Q(kind__in=chain_kinds()))
    return scope_reports(user, base)
