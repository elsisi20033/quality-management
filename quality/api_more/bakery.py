"""The bread orders, for the API («أوردرات العيش»)."""
from django.db.models import F

from ..api import _as_date, _branch
from .common import _need


def _order(one):
    slot = one["slot"]
    return {"name": slot.name, "goes_to": "store" if slot.to_store else "bakery", "day": slot.day, "deliver_at": slot.deliver_at, "deadline": slot.deadline_at, "closed": not one["open"],
            "fixed_schedule": slot.fixed,
            "totals": [{"bread": t["name"], "unit": t["unit"], "quantity": t["quantity"]} for t in one["totals"]],
            "branches": [{"branch": _branch(row["branch"]),
                          "confirmed_by": _person(row["order"]), "confirmed_at": row["order"].saved_at if row["order"] else None,
                          "breads": [{"bread": c["name"], "quantity": c["quantity"], "usual": c["standing"]}
                                     for c in row["cells"]]} for row in one["rows"]]}


def _person(order):
    who = order.saved_by if order else None
    return (who.get_full_name() or who.username) if who else None


def data_bread_orders(bqs, day=None, user=None):
    """The coming orders, or a day's. Needs the page's permission; whoever may change the settings gets the times too."""
    from ..bakery.make_page import sheet_for
    from ..bakery.setup_page import BASIC, MORE
    from ..models import BakeryRound, BakerySettings, BreadType
    from ..permissions import can
    _need(user, "bread_make.view", "bread_store.view", "bread_order.view")
    day = _as_date(day, "day")
    out = {"day": day, "results": [_order(one) for one in sheet_for(user, day)]}
    if can(user, "bakery_settings.edit"):
        s = BakerySettings.get()
        out["settings"] = {name: getattr(s, name) for name in (*BASIC, *MORE)}
        out["times"] = [
            {"name": r.name, "time": r.time, "deadline": r.deadline, "groups": [g.name for g in r.groups.all()],
             "goes_to": "store" if r.to_store else "bakery", "shows_hours_before": r.opens_hours, "fixed": r.fixed,
             "active": r.active} for r in BakeryRound.objects.prefetch_related("groups")]
        out["breads"] = list(BreadType.objects.values("name", "unit", "active", group_name=F("group__name")))
    return out
