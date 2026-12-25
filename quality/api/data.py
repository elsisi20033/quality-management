"""The data of each endpoint: branches, items, reports, one report, the PDF-like report, shifts, photos."""
from decimal import Decimal

from django.db.models import Count, Max, Q
from django.utils import timezone

from .. import report
from ..general import current as general
from ..models import Branch, Evaluation, Item, LinePhoto, default_scale
from .core import MAX_LIMIT, TYPE_LABELS, ApiError, _as_date, _as_int, _report, _reports
from .shapes import _branch, _eval_summary, _user


def data_branches(bqs, active_only=False, user=None):
    from ..permissions import can, scope_reports
    placed = user is None or can(user, "branches.view")   # the location is on «الفروع والبنود»
    evs = Evaluation.objects.filter(branch__in=bqs, kind="quality")
    if user is not None:
        evs = scope_reports(user, evs)
    stats = {r["branch"]: r for r in evs.values("branch")
             .annotate(n=Count("id"), last=Max("date"))}
    qs = bqs.filter(active=True) if active_only else bqs
    return {"results": [
        {**_branch(b), "order": b.order, "evaluations": stats.get(b.pk, {}).get("n", 0),
         "last_evaluation": stats.get(b.pk, {}).get("last"),
         **({"location": {"latitude": b.latitude, "longitude": b.longitude, "radius_m": b.radius_m}
             if b.latitude is not None else None} if placed else {})} for b in qs.order_by("order", "id")]}


def data_items(location_type=None, report="quality", user=None):
    t = location_type or None
    report = _report(report)
    if t and t not in TYPE_LABELS:
        raise ApiError(400, f"'type' must be one of: {', '.join(TYPE_LABELS)}")
    from ..models import Scales, report_types
    from ..permissions import can, sees_report
    if user is not None and not (can(user, "items.view") or sees_report(user, report_types()[report])):
        raise ApiError(403, "not allowed: this report isn't shown to you")
    scales = Scales()
    out = []
    for it in Item.objects.filter(active=True, kind=report).select_related("department").prefetch_related("scopes").order_by("order", "id"):
        scores = {sc.location_type: sc.max_score for sc in it.scopes.all()}
        if t and t not in scores:
            continue
        sc = scales.for_item(it)
        out.append({"id": it.pk, "section": it.section, "name": it.name, "short_name": it.label,
                    "scores": scores, **({"max_score": scores[t]} if t else {}),
                    "rating": {"scale": sc.name, "out_of": sc.top, "options": sc.opts}, "critical": it.critical,
                    # who answers for it when it isn't the branch (then it isn't in the branch's percentage)
                    "department": it.department.name if it.department else None,
                    **({"reading": {"min": it.min_value, "max": it.max_value, "unit": it.unit}} if it.measured else {})})
    return {"type": t, "report": report, "count": len(out), "results": out}


def data_evaluations(bqs, branch=None, date_from=None, date_to=None, order="new", limit=100, offset=0,
                     report="quality", user=None):
    qs = (_reports(bqs, user).filter(kind=_report(report))
          .select_related("branch", "created_by", "updated_by").prefetch_related("lines__department"))
    if (b := _as_int(branch, "branch")) is not None:
        qs = qs.filter(branch_id=b)
    if d := _as_date(date_from, "from"):
        qs = qs.filter(date__gte=d)
    if d := _as_date(date_to, "to"):
        qs = qs.filter(date__lte=d)
    order = order or "new"
    if order not in ("new", "old"):
        raise ApiError(400, "'order' must be 'new' or 'old'")
    qs = qs.order_by("date", "branch__name") if order == "old" else qs.order_by("-date", "branch__name")
    limit = _as_int(limit, "limit") or 100
    offset = _as_int(offset, "offset") or 0
    if not (1 <= limit <= MAX_LIMIT) or offset < 0:
        raise ApiError(400, f"'limit' must be 1..{MAX_LIMIT} and 'offset' >= 0")
    return {"count": qs.count(), "limit": limit, "offset": offset,
            "results": [_eval_summary(e, user) for e in qs[offset:offset + limit]]}


def data_evaluation(bqs, pk, photo_ref, user=None, action_photo_ref=None):
    """photo_ref(photo) -> how a photo is referenced (URL for the key API, id for MCP); action_photo_ref the same
    for the photos after a fix in the corrective actions (default: photo_ref)."""
    from ..api_more import action_json, approval_json
    from ..permissions import can
    e = (_reports(bqs, user).select_related("branch", "created_by", "updated_by", "approved_by")
         .prefetch_related("lines__photos", "lines__department", "changes__user", "actions__photos",
                           "actions__updated_by", "actions__cause_type", "actions__picked_dept", "actions__dept", "actions__dispute_by", "actions__dispute_decided_by").filter(pk=pk).first())
    if not e:
        raise ApiError(404, f"evaluation {pk} not found")
    # corrective actions, as on the report's page: once the report is past «waiting for approval»
    actions = {a.line_id: a for a in e.actions.all()} if e.status and e.status != "pending" else {}
    sections = {}
    for l in e.lines.all():
        sec = sections.setdefault(l.section or "بدون قسم", {"name": l.section or "بدون قسم", "score": Decimal(0),
                                                          "max_score": Decimal(0), "lines": []})
        sec["score"] += l.score
        sec["max_score"] += l.max_score
        sec["lines"].append({"item_id": l.item_id, "item": l.item_name, "rating": l.rating, "out_of": l.out_of,
                             "rating_label": l.label, "problem": l.problem, "score": l.score,
                             "max_score": l.max_score, "note": l.note, "critical": l.critical,
                             "department": l.department.name if l.department else None,
                             # reported to maintenance before the visit («البلاغات»): the score is maintenance's
                             "claim_id": l.claim_id, "reported_at": l.claimed_at,
                             **({"reading": {"value": l.value, "min": l.min_value, "max": l.max_value,
                                             "unit": l.unit}} if l.value is not None else {}),
                             "photos": [photo_ref(ph) for ph in l.photos.all()],
                             **({"corrective_action": action_json(actions[l.pk], action_photo_ref or photo_ref)}
                                if l.pk in actions else {})})
    for sec in sections.values():
        sec["percent"] = (sec["score"] / sec["max_score"] * 100).quantize(Decimal("0.1")) if sec["max_score"] else 0
    return {
        **_eval_summary(e, user), "notes": e.notes, "sections": list(sections.values()),
        "approval_detail": approval_json(e),
        # who changed what: «سجل التعديلات», as on the report's page (None = not shown to this user)
        "history": None if user is not None and not can(user, "audit.view") else [{"at": c.at, "by": _user(c.user) or c.user_label, "created": c.created,
                     "old_percent": c.old_percent, "new_percent": c.new_percent, "changes": c.details}
                    for c in e.changes.all()],
    }


def data_report(bqs, branch=None, date_from=None, date_to=None, kind="quality", user=None):
    today = timezone.localdate()
    date_from = _as_date(date_from, "from") or today.replace(day=1)
    date_to = _as_date(date_to, "to") or today
    if date_from > date_to:
        date_from, date_to = date_to, date_from
    if (b := _as_int(branch, "branch")) is not None:
        bqs = bqs.filter(pk=b)
    kind = _report(kind)
    evs = _reports(bqs, user).filter(kind=kind, date__gte=date_from, date__lte=date_to)
    from ..models import rtype
    if not rtype(kind).by_chain:
        evs = evs.filter(branch__in=bqs)
    elif b is not None:
        evs = evs.filter(branch_id=b)
    if evs.count() > general().export_reports:
        raise ApiError(400, f"more than {general().export_reports} reports in this period: ask for a shorter one")
    evs = list(evs.select_related("branch", "created_by").prefetch_related("lines__item", "lines__photos")
               .order_by("date"))
    # a visit can be on a branch outside the caller's own (they see it because of who made it)
    brs = list(Branch.objects.filter(Q(pk__in=bqs) | Q(pk__in={e.branch_id for e in evs})).order_by("order", "id"))
    data = report.build(evs, brs)

    def problem(p):
        return {"item": p["label"], "full_name": p["full"], "section": p["section"], "status": p["status"],
                "status_label": p["status_label"], "times": p["times"], "seen_in_visits": p["seen"],
                "last_rating": p["last"], "last_note": p["last_note"], "trail": p["trail"]}

    return {
        "from": date_from, "to": date_to, "total_visits": data["total_visits"], "average_percent": data["avg"],
        "report": kind, "out_of": default_scale(kind).top,
        "status_meaning": {"recurring": "problem in 2+ visits and still present in the last one",
                           "open": "problem seen once (latest visit)",
                           "improved": "was a problem, not a problem in the latest visit"},
        "branches": [{
            "branch": _branch(r["branch"]),
            "summary": {k: r["s"][k] for k in ("visits", "avg", "first", "last", "delta")} | {
                "recurring": len(r["s"]["recurring"]), "open": len(r["s"]["open"]),
                "improved": len(r["s"]["improved"])},
            "visits": [{"evaluation_id": v["e"].pk, "date": v["date"], "score": v["score"], "max_score": v["max"],
                        "percent": v["pct"], "problems": v["problems"], "zeros": v["zeros"], "by": v["by"]}
                       for v in r["visits"]],
            "sections": r["sections"],
            "problems": [problem(p) for p in r["problems"]],
        } for r in data["reports"]],
        "cross_branch_problems": data["cross"],
    }


def data_shifts(bqs, day=None, user=None):
    """Shifts on one day (default today): per person their shifts, whether on shift now, last location (branch,
    inside or how far, how long ago) and the branches they were in. user None: everyone; a user (API key owner or remote
    MCP): the people under them in the organisation chart, as on their team map. No trail of locations."""
    from django.contrib.auth import get_user_model

    from ..tracking import day_rows, team_users
    day = _as_date(day, "date") or timezone.localdate()
    if user is None:
        people = list(get_user_model().objects.filter(is_active=True, profile__isnull=False).select_related("profile"))
    else:
        from ..permissions import sees_team_map
        # same gate as the app's team map: no team_map.view, no locations
        people = team_users(user) if sees_team_map(user) else []
    rows = day_rows(people, day)
    for r in rows:
        r.pop("trail", None)
        r["events"] = [{"at": p["at"], "kind": p["kind"], "label": p["source"]} for p in r.pop("points", [])]
    return {"date": day, "live": day == timezone.localdate(), "team_size": len(people),
            "on_shift_now": sum(1 for r in rows if r["on_shift"]), "people": rows,
            "meaning": {"on_shift": "has an open shift", "stale": "on shift but no location for a while "
                        "(the app is closed on the phone)", "last.inside": "inside the branch's radius",
                        "last.dist": "distance from the nearest branch", "visits": "time spent inside branches"}}


def photo_for(bqs, pk, user=None):
    p = LinePhoto.objects.filter(pk=pk, line__evaluation__in=_reports(bqs, user)).first()
    if not p or not p.image:
        raise ApiError(404, f"photo {pk} not found")
    return p
