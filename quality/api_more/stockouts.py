"""The products that ran out in the branches, for the API («لاست المنتجات»)."""
from django.utils import timezone

from ..api import _as_int, _branch
from .common import _need, _page, _range

DAYS = 30   # the period when no dates are given


def _stockout(out, now):
    return {"id": out.pk, "branch": _branch(out.branch), "product": out.product_name, "from": out.started_at,
            "until": out.until, "to": out.ended_at, "minutes": out.seconds(now) // 60}


def _total(rows):
    return [{"name": row["name"], "times": row["count"], "minutes": row["seconds"] // 60} for row in rows]


def data_stockouts(bqs, date_from=None, date_to=None, branch=None, limit=None, offset=None, user=None):
    """What is out now, and the log of a period with its totals. Needs «لاست المنتجات: يشوف»; whoever may change the
    settings gets the products and the settings too."""
    from ..models import MenuProduct, StockoutSettings
    from ..permissions import can
    from ..stockouts.common import open_now
    from ..stockouts.page import log_filter
    from ..stockouts.setup_page import BASIC, MORE
    from ..stockouts.summary import totals
    _need(user, "stockout.view")
    now = timezone.now()
    start, end = _range(date_from, date_to, days=DAYS)
    end = end or timezone.localdate()
    log = log_filter(user, start, end, _as_int(branch, "branch") or "")
    limit, offset, rows = _page(log, limit, offset)
    found = totals(list(log), now)
    out = {"date_from": start, "date_to": end, "open_now": [_stockout(o, now) for o in open_now(user)],
           "products": _total(found["products"]), "branches": _total(found["branches"]),
           "count": log.count(), "limit": limit, "offset": offset, "results": [_stockout(o, now) for o in rows]}
    if can(user, "stockout_settings.edit"):
        s = StockoutSettings.get()
        out["settings"] = [{"key": f, "name": str(s._meta.get_field(f).verbose_name), "value": getattr(s, f)}
                           for f in (*BASIC, *MORE)]
        out["product_list"] = [{"name": p.name, "group": p.group.name if p.group else None, "active": p.active}
                               for p in MenuProduct.objects.select_related("group")]
    return out
