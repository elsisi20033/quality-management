"""When the branches and the call centre stopped working, for the API («توقف العمل»)."""
from django.utils import timezone

from ..api import ApiError, _branch
from .common import _need, _page, _range
from .stockouts import _total

DAYS = 30   # the period when no dates are given


def _stoppage(one, now):
    return {"id": one.pk, "place": one.place, "branch": _branch(one.branch) if one.branch_id else None,
            "reason": one.reason_name, "note": one.note, "from": one.started_at, "to": one.ended_at,
            "minutes": one.seconds(now) // 60}


def data_stoppages(bqs, date_from=None, date_to=None, place=None, limit=None, offset=None, user=None):
    """What is stopped now, and the log of a period with its totals. Needs «توقف الفروع» or «توقف الكول سنتر»: يشوف, and
    gives only what the person may see; whoever may change the settings gets the reasons and the settings too."""
    from ..models import StoppageReason, StoppageSettings
    from ..permissions import can
    from ..stoppages.common import CENTRE, open_now
    from ..stoppages.page import log_filter, totals
    from ..stoppages.setup_page import BASIC, MORE
    _need(user, "stoppage.view", "stoppage_centre.view")
    place = str(place or "")
    if place and place != CENTRE and not place.isdecimal():
        raise ApiError(400, f"place must be a branch id or «{CENTRE}»")
    now = timezone.now()
    start, end = _range(date_from, date_to, days=DAYS)
    end = end or timezone.localdate()
    log = log_filter(user, start, end, place)
    limit, offset, rows = _page(log, limit, offset)
    found = totals(list(log), now)
    out = {"date_from": start, "date_to": end, "open_now": [_stoppage(one, now) for one in open_now(user)],
           "places": _total(found["places"]), "reasons": _total(found["reasons"]),
           "count": log.count(), "limit": limit, "offset": offset, "results": [_stoppage(one, now) for one in rows]}
    if can(user, "stoppage_settings.edit"):
        s = StoppageSettings.get()
        out["settings"] = [{"key": f, "name": str(s._meta.get_field(f).verbose_name), "value": getattr(s, f)}
                           for f in (*BASIC, *MORE)]
        out["reason_list"] = list(StoppageReason.objects.values("name", "needs_note", "active"))
    return out
