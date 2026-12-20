"""Shared by the endpoints: checking a permission, paging and a date range."""
import datetime

from django.utils import timezone

from ..api import (  # noqa: E402
    ApiError,
    _as_date,
    _as_int,
)
from ..permissions import AREA_LABELS, can


def _need(user, *caps):
    """The user needs one of `caps` (the permission of the matching page in the app); None (inside the server)
    passes."""
    if user is not None and not any(can(user, c) for c in caps):
        raise ApiError(403, "not allowed: needs the «" + "» or «".join(_cap_label(c) for c in caps)
                       + "» permission in the app")


def _cap_label(cap):
    area, _, action = cap.rpartition(".")
    from ..permissions import ACTION_LABELS
    return f"{AREA_LABELS.get(area, area)}: {ACTION_LABELS.get(action, action)}"


def _page(qs, limit, offset, default=100, top=500):
    limit = _as_int(limit, "limit") or default
    offset = _as_int(offset, "offset") or 0
    if not (1 <= limit <= top) or offset < 0:
        raise ApiError(400, f"'limit' must be 1..{top} and 'offset' >= 0")
    return limit, offset, qs[offset:offset + limit]


def _range(date_from, date_to, days=None):
    """Dates from the request; with `days`, a missing start is that many days before the end (or today)."""
    d_to = _as_date(date_to, "to")
    d_from = _as_date(date_from, "from")
    if days and not d_from:
        d_from = (d_to or timezone.localdate()) - datetime.timedelta(days=days)
    if d_from and d_to and d_from > d_to:
        d_from, d_to = d_to, d_from
    return d_from, d_to
