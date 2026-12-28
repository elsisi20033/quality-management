"""«فريقي» and «بديل الإجازات» for the API: the people under this person, and who stands in for whom."""
from django.utils import timezone

from ..api import ApiError, _user
from ..permissions import can
from .common import _need


def _absent(r):
    """Someone who doesn't open the app: since when (None = never opened) and the work stopped at them."""
    return {"id": r.user_id, "name": _user(r.user), "job": r.job, "last_opened": r.since, "stopped_claims": r.claims,
            "stopped_reports": r.reports, "stopped_department_items": r.items, "late": r.late}


def data_team(bqs, user=None):
    """The people in the jobs under this person's, online or not, what they are doing, their branches and the reports
    they made this week, per branch; and who of them stopped opening the app. Needs «فريقي: يشوف» and jobs under theirs in the chart."""
    from ..absent.page import visible
    from ..absent.setup_page import AbsentForm
    from ..accounts.org import has_team, team_tree
    from ..models import AbsentSettings
    _need(user, "team.view")
    if not has_team(user):
        raise ApiError(403, "not allowed: no job is under yours in the organisation chart")
    tree, start, end = team_tree(user)
    people = [{
        "id": m["u"].pk, "name": _user(m["u"]), "job": n["role"].name, "depth": n["depth"], "online": m["online"],
        "doing": m["activity"], "last_seen": m["p"].last_seen, "branches": "all" if m["all"] else m["branches"],
        "reports_this_week": [{"report": name, "count": count} for name, count in m["week_all"]],
        "this_week_by_branch": [{"branch": r["branch"], "reports": {k: v for k, v in r.items()
                                                                    if k not in ("branch", "counts") and v}}
                                for r in m["week"]]} for n in tree for m in n["people"]]
    out = {"absent": [_absent(r) for r in visible(user)]}
    if can(user, "users.edit"):
        s = AbsentSettings.get()
        out["absent_settings"] = [{"key": f, "name": str(s._meta.get_field(f).verbose_name), "value": getattr(s, f)}
                                  for f in AbsentForm.Meta.fields]
    return {**out, "week_start": start, "week_end": end, "count": len(people),
            "online_now": sum(1 for p in people if p["online"]), "results": people}


def delegation_rows(user):
    """The substitutes of now and later that this person may see on «بديل الإجازات» (None: all of them)."""
    from ..accounts.delegation import _people
    from ..models import Delegation
    today = timezone.localdate()
    rows = Delegation.objects.filter(end__gte=today)
    if user is not None:
        rows = rows.filter(absent__in=_people(user)) if can(user, "substitutes.view") else rows.none()
    return [{"absent": _user(d.absent), "substitute": _user(d.substitute), "from": d.start, "to": d.end,
             "note": d.note, "now": d.start <= today <= d.end}
            for d in rows.select_related("absent", "substitute").order_by("start", "id")]


def data_substitutes(bqs, user=None):
    """Who takes whose approvals while they are away, now and later. Needs «بديل الإجازات: يشوف»."""
    _need(user, "substitutes.view")
    return {"results": delegation_rows(user)}
