"""The claims for the API: the problems the branches reported, to maintenance, human resources or another
department («البلاغات»)."""
from ..api import ApiError, _as_int, _branch, _user
from ..permissions import allowed_branches, can, scope_reports
from .clean import clean
from .common import _need, _page


def _claim(c, seen):
    return {"id": c.pk, "kind": c.kind, "department": c.side if c.dept or c.is_maintenance else None, "sent_together": c.batch_id,
            "sent_to_department_at": c.routed_at, "branch": _branch(c.branch), "equipment": c.equipment, "problem": c.problem,
            "interim": c.interim, "people_needed": c.staff_count, "shift": c.staff_shift, "item": c.item.name if c.item else None,
            "items": [i.name for i in c.items],   # every item it affects; `item` is the first of them
            "urgency": c.urgency_name,
            "maintenance_type": c.maint_type.name if c.maint_type else None,   # structural, or inside the branch
            "counts_on": c.charged_to or None, "counts_on_decided_at": c.charged_at,   # the quality team's decision
            "state": c.state, "state_label": c.state_label, "opened_by": c.opener, "opened_at": c.opened_at,
            "repair_by": c.due, "deadline": c.deadline, "late": c.late, "fixed_at": c.fixed_at,
            "closed_at": c.closed_at, "times_sent_back": c.reopened, "photos": len(c.photos.all()),
            "log": [{"at": e.at, "by": (e.user.first_name or e.user.username) if e.user else None, "text": e.text}
                    for e in c.events.all()],
            # the reports where the supervisor confirmed it is the same problem: the score is on that department there
            "moved_in_evaluations": sorted({l.evaluation_id for l in c.lines.all() if l.evaluation_id in seen})}


def _settings():
    from ..claims.setup_page import ClaimForm
    from ..models import Claim, ClaimPolicy, ClaimSettings, ClaimStaffProblem, ClaimUrgency, MaintenanceType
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
            "staff_problems": list(ClaimStaffProblem.objects.values("name", "active")),
            "maintenance_types": list(MaintenanceType.objects.values("name", "active")),
            "urgencies": list(ClaimUrgency.objects.values("name", "hours", "urgent", "active"))}


def _claims(bqs, user):
    """The claims this person may see. A key of no one: without the staff claims, which only some people may see
    (claims/staff.py)."""
    from ..claims import visible
    from ..models import Claim
    _need(user, "claim.view")
    return Claim.objects.filter(branch__in=bqs).exclude(kind="staff") if user is None else visible(user)


def _whole(qs):
    """With everything `_claim` reads."""
    return (qs.select_related("branch", "item", "urgency", "opened_by", "dept", "charge_dept", "maint_type")
            .prefetch_related("events__user", "lines", "photos", "more_items"))


def _reports_seen(claims, user):
    """The ids of the reports these claims were found in that this person may open."""
    from ..models import Evaluation
    reports = Evaluation.objects.filter(lines__claim__in=[c.pk for c in claims])
    return set((reports if user is None else scope_reports(user, reports)).values_list("pk", flat=True))


def _in_state(qs, state):
    """The claims in one state, or on the page's tabs «متأخرة» (late) and «مستنية تحديد الجودة» (charge)."""
    from ..claims.page import _in_tab
    from ..models import Claim
    known = [*dict(Claim.STATES), "late", "charge"]
    if state not in known:
        raise ApiError(400, "'state' must be one of: " + ", ".join(known))
    return _in_tab(qs, state) if state in ("late", "charge") else qs.filter(state=state)


def data_claims(bqs, branch=None, state=None, kind=None, limit=100, offset=0, user=None):
    """The claims this person may see (of their branches or department), newest first, and the reports' items that wait
    on maintenance too. Needs «البلاغات: يشوف»; the settings are given to who may change them."""
    from ..claims.others import open_items
    from ..models import Branch, Claim
    qs = _claims(bqs, user)
    if kind and kind not in dict(Claim.KINDS):
        raise ApiError(400, "'kind' must be one of: " + ", ".join(dict(Claim.KINDS)))
    if kind:
        qs = qs.filter(kind=kind)
    if (b := _as_int(branch, "branch")) is not None:
        qs = qs.filter(branch_id=b)
    if state:
        qs = _in_state(qs, state)
    limit, offset, rows = _page(_whole(qs), limit, offset)
    seen = _reports_seen(rows, user)
    out = {"count": qs.count(), "limit": limit, "offset": offset, "results": [_claim(c, seen) for c in rows]}
    if user is not None and kind in (None, "", "maintenance") and not state:   # beside the claims, as on the page
        one = allowed_branches(user, Branch.objects.filter(pk=b)).first() if b is not None else None
        out["maintenance_items_in_reports"] = clean(open_items(user, one) if b is None or one else [])
    if user is None or can(user, "claim_settings.edit"):
        out["settings"] = _settings()
    return out


def data_claim(bqs, pk, photo_ref, user=None):
    """One claim in full: its photos before and after the repair, and who it waits for."""
    from ..claims import approvers, chargers, waits_for_quality
    c = _whole(_claims(bqs, user)).filter(pk=pk).first()
    if c is None:
        raise ApiError(404, f"claim {pk} not found")
    names = lambda people: [_user(u) for u in people]
    photos = c.photos.all()
    return {**_claim(c, _reports_seen([c], user)),
            "suggested_department": c.suggested.name if c.suggested else None,
            "counts_on_decided_by": _user(c.charged_by),
            "photos": [photo_ref(p) for p in photos if not p.after],
            "photos_after_repair": [photo_ref(p) for p in photos if p.after],
            "waits_for_approval_of": names(approvers(c)) if c.state == "approve" else [],
            "waits_for_quality_decision_of": names(chargers(c)) if waits_for_quality(c) else []}


def claim_photo_for(bqs, pk, user=None):
    from ..models import ClaimPhoto
    p = ClaimPhoto.objects.filter(pk=pk, claim__in=_claims(bqs, user)).first()
    if not p or not p.image:
        raise ApiError(404, f"claim photo {pk} not found")
    return p
