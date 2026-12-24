"""The claims for the API: the problems the branches reported, to maintenance, human resources or another
department («البلاغات»)."""
from ..api import ApiError, _as_int, _branch
from ..permissions import can, scope_reports
from .common import _need, _page


def _claim(c, seen):
    return {"id": c.pk, "kind": c.kind, "department": c.side if c.dept or c.is_maintenance else None, "sent_together": c.batch_id,
            "sent_to_department_at": c.routed_at, "branch": _branch(c.branch), "equipment": c.equipment, "problem": c.problem,
            "interim": c.interim, "people_needed": c.staff_count, "shift": c.staff_shift, "item": c.item.name if c.item else None, "urgency": c.urgency_name,
            "counts_on": c.charged_to or None, "counts_on_decided_at": c.charged_at,   # the quality team's decision
            "state": c.state, "state_label": c.state_label, "opened_by": c.opener, "opened_at": c.opened_at,
            "repair_by": c.due, "deadline": c.deadline, "late": c.late, "fixed_at": c.fixed_at,
            "closed_at": c.closed_at, "times_sent_back": c.reopened, "photos": c.photos.count(),
            "log": [{"at": e.at, "by": (e.user.first_name or e.user.username) if e.user else None, "text": e.text}
                    for e in c.events.all()],
            # the reports where the supervisor confirmed it is the same problem: the score is on that department there
            "moved_in_evaluations": sorted({l.evaluation_id for l in c.lines.all() if l.evaluation_id in seen})}


def _settings():
    from ..claims.setup_page import ClaimForm
    from ..models import Claim, ClaimPolicy, ClaimSettings, ClaimUrgency
    s = ClaimSettings.get()

    def value(name):
        field = s._meta.get_field(name)
        if field.many_to_many:
            return [str(row) for row in getattr(s, name).all()]
        return str(getattr(s, name) or "") if field.is_relation else getattr(s, name)

    return {"fields": [{"key": f, "name": str(s._meta.get_field(f).verbose_name), "value": value(f)}
                       for f in ClaimForm.Meta.fields],
            "steps": [{"kind": kind, **{f.name: getattr(ClaimPolicy.get(kind), f.name) for f in ClaimPolicy._meta.fields
                                        if f.name not in ("id", "kind")}} for kind, _ in Claim.KINDS],
            "urgencies": list(ClaimUrgency.objects.values("name", "hours", "urgent", "active"))}


def data_claims(bqs, branch=None, state=None, kind=None, limit=100, offset=0, user=None):
    """The claims this person may see (of their branches or department), newest first. Needs «البلاغات: يشوف»; the
    settings are given to who may change them."""
    from ..claims import visible
    from ..models import Claim, Evaluation
    _need(user, "claim.view")
    if state and state not in dict(Claim.STATES):
        raise ApiError(400, "'state' must be one of: " + ", ".join(dict(Claim.STATES)))
    if kind and kind not in dict(Claim.KINDS):
        raise ApiError(400, "'kind' must be one of: " + ", ".join(dict(Claim.KINDS)))
    # a key of no one: without the staff claims, which only some people may see (claims/staff.py)
    qs = Claim.objects.filter(branch__in=bqs).exclude(kind="staff") if user is None else visible(user)
    if kind:
        qs = qs.filter(kind=kind)
    if (b := _as_int(branch, "branch")) is not None:
        qs = qs.filter(branch_id=b)
    if state:
        qs = qs.filter(state=state)
    limit, offset, rows = _page(qs.select_related("branch", "item", "urgency", "opened_by", "dept", "charge_dept")
                                .prefetch_related("events__user", "lines", "photos"), limit, offset)
    reports = Evaluation.objects.filter(lines__claim__in=[c.pk for c in rows])
    seen = set((reports if user is None else scope_reports(user, reports)).values_list("pk", flat=True))
    out = {"count": qs.count(), "limit": limit, "offset": offset, "results": [_claim(c, seen) for c in rows]}
    if user is None or can(user, "claim_settings.edit"):
        out["settings"] = _settings()
    return out
