"""The claims for the API: the faults the branches reported to maintenance («البلاغات»)."""
from ..api import ApiError, _as_int, _branch
from ..permissions import can, scope_reports
from .common import _need, _page


def _claim(c, seen):
    return {"id": c.pk, "branch": _branch(c.branch), "equipment": c.equipment, "problem": c.problem,
            "interim": c.interim, "item": c.item.name if c.item else None, "urgency": c.urgency_name,
            "state": c.state, "state_label": c.get_state_display(), "opened_by": c.opener, "opened_at": c.opened_at,
            "repair_by": c.due, "deadline": c.deadline, "late": c.late, "fixed_at": c.fixed_at,
            "closed_at": c.closed_at, "times_sent_back": c.reopened, "photos": c.photos.count(),
            "log": [{"at": e.at, "by": (e.user.first_name or e.user.username) if e.user else None, "text": e.text}
                    for e in c.events.all()],
            # the reports where the supervisor confirmed it is the same problem: the score is on maintenance there
            "moved_in_evaluations": sorted({l.evaluation_id for l in c.lines.all() if l.evaluation_id in seen})}


def _settings():
    from ..claims.setup_page import ClaimForm
    from ..models import ClaimSettings, ClaimUrgency
    s = ClaimSettings.get()
    value = lambda f: str(getattr(s, f) or "") if s._meta.get_field(f).is_relation else getattr(s, f)
    return {"fields": [{"key": f, "name": str(s._meta.get_field(f).verbose_name), "value": value(f)}
                       for f in ClaimForm.Meta.fields],
            "urgencies": list(ClaimUrgency.objects.values("name", "hours", "active"))}


def data_claims(bqs, branch=None, state=None, limit=100, offset=0, user=None):
    """The claims on the branches this person may see, newest first. Needs «بلاغات الصيانة: يشوف»; the settings are given to
    who may change them."""
    from ..models import Claim, Evaluation
    _need(user, "claim.view")
    if state and state not in dict(Claim.STATES):
        raise ApiError(400, "'state' must be one of: " + ", ".join(dict(Claim.STATES)))
    qs = Claim.objects.filter(branch__in=bqs)
    if (b := _as_int(branch, "branch")) is not None:
        qs = qs.filter(branch_id=b)
    if state:
        qs = qs.filter(state=state)
    limit, offset, rows = _page(qs.select_related("branch", "item", "urgency", "opened_by")
                                .prefetch_related("events__user", "lines", "photos"), limit, offset)
    reports = Evaluation.objects.filter(lines__claim__in=[c.pk for c in rows])
    seen = set((reports if user is None else scope_reports(user, reports)).values_list("pk", flat=True))
    out = {"count": qs.count(), "limit": limit, "offset": offset, "results": [_claim(c, seen) for c in rows]}
    if user is None or can(user, "claim_settings.edit"):
        out["settings"] = _settings()
    return out
