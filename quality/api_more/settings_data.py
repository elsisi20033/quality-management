"""The settings pages for the API: «الإعدادات العامة», the alerts, the report types and the cause types. Each part is
given only to who may open its page."""
from ..api import ApiError
from ..permissions import can


def _general():
    """«الإعدادات العامة», in the sections of its page."""
    from ..general import current
    from ..general_page import SECTIONS
    s = current()
    field = lambda name: s._meta.get_field(name).verbose_name
    value = lambda name: bool(s.logo) if name == "logo" else getattr(s, name)   # the logo: is there one?
    return [{"section": key, "title": title, "settings": [{"key": f, "name": field(f), "value": value(f)}
                                                          for f in (*basic, *more)]} for key, _, title, basic, more in SECTIONS]


def _alerts(user):
    """The alerts of each part this person may see: on or off, who gets them and their text."""
    from ..alerts.page import part_context
    from ..alerts.registry import parts
    out = []
    for p in parts():
        ctx = part_context(user, p["key"])
        if ctx is None:
            continue
        names = dict(ctx["choices"])
        out.append({"part": p["key"], "title": p["title"], "alerts": [{
            "key": r["a"].key, "name": r["a"].name, "when": r["a"].when, "on": r["on"],
            "sent_to": [names.get(c, c) for c in r["to"]] if r["a"].to is not None else r["a"].who,
            "always_sent_to": r["a"].who if r["a"].to is not None else "",
            "reports_with_other_people": {x["label"]: [names.get(c, c) for c in x["to"]] for x in r["reports"]},
            "text": r["text"], "changed": r["changed"]} for r in ctx["rows"]]})
    return out


def _report_types():
    from ..models import report_types
    return [{"key": k, "name": t.name, "mode": t.mode, "period": t.period, "seen_by": t.audience, "active": t.active,
             "due_time": t.due_time, "due_days": t.due_days, "department": t.department.name if t.department else None,
             "dashboard_card": t.follow}
            for k, t in report_types().items()]


def _cause_types():
    from ..models import CauseType
    return [{"id": c.pk, "name": c.name, "help": c.help, "active": c.active,
             "sent_to_department": c.department.name if c.department else None}
            for c in CauseType.objects.select_related("department")]


def data_settings(bqs, user=None):
    """The app's settings as they are now, only the parts whose page this person may open."""
    out = {}
    if can(user, "general.view"):
        out["general"] = _general()
    if can(user, "rtypes.view"):
        out["report_types"] = _report_types()
    if can(user, "approval_settings.view"):
        out["cause_types"] = _cause_types()
    if shown := _alerts(user):
        out["alerts"] = shown
    if not out:
        raise ApiError(403, "not allowed: none of the settings pages is open to you")
    return out
