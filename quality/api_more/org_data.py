"""The visit plan, the weekly / monthly reports, people and jobs."""
import datetime

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from ..api import (  # noqa: E402
    ApiError,
    _as_date,
    _as_int,
    _branch,
    _user,
)
from ..models import Branch
from ..permissions import can
from .common import _need
from .team_data import delegation_rows

# ---------------------------------------------------------------- visit plan

def data_plan(bqs, week=None, person=None, user=None):
    """One week's visit plan (Saturday to Friday): per person, each planned visit and whether it was done.
    The user sees the people they plan for, or their own plan (None: everyone)."""
    from ..models import PlannedVisit, report_types, week_start
    from ..plans import STATES, counts, plannable, week_status
    today = timezone.localdate()
    start = week_start(_as_date(week, "week") or today)
    end = start + datetime.timedelta(days=6)
    qs = PlannedVisit.objects.filter(date__range=(start, end)).select_related("branch", "assignee", "planned_by")
    if user is not None:
        _need(user, "plan.view")
        people = plannable(user) if can(user, "plan.edit") or can(user, "plan.delete") else []
        qs = qs.filter(assignee__in=people or [user])
    if (p := _as_int(person, "person")) is not None:
        qs = qs.filter(assignee_id=p)
    plans = week_status(list(qs), start, today)
    types = report_types()
    by_person = {}
    for pv in plans:
        by_person.setdefault(pv.assignee, []).append(pv)
    return {
        "week_start": start, "week_end": end, "total": counts(plans), "proposed": _proposed_week(start, today, user),
        "states": {k: v[0] for k, v in STATES.items()},
        "people": [{"user_id": u.pk, "name": _user(u), "counts": counts(ps), "visits": [{
            "date": pv.date, "branch": _branch(pv.branch), "report": pv.kind,
            "report_label": types[pv.kind].name if pv.kind in types else pv.kind, "state": pv.state,
            "state_label": STATES.get(pv.state, (pv.state,))[0], "note": pv.note,
            "planned_by": _user(pv.planned_by)} for pv in ps]}
            for u, ps in sorted(by_person.items(), key=lambda kv: _user(kv[0]) or "")],
    }


def _proposed_week(start, today, user):
    """«الخطة المقترحة للأسبوع»: the visits the app proposes and nobody added yet, for whoever plans (else None)."""
    from .. import plan_week
    from ..permissions import allowed_branches
    from ..plan_priority import needs_visit
    from ..plans import plannable
    if user is None or not can(user, "plan.edit") or not (people := plannable(user)):
        return None
    needs = needs_visit(allowed_branches(user, Branch.objects.filter(active=True)), today, user)
    return [{"date": r["date"], "branch": _branch(r["branch"]), "person": _user(r["who"]), "why": r["why"]}
            for r in plan_week.suggest(people, needs, start, today)]


# ---------------------------------------------------------------- weekly / monthly reports

def data_periodic(bqs, kind="weekly", limit=12, user=None, pdf_ref=None):
    """The weekly reports for management and the monthly report of each branch that were made (their summary
    numbers, as sent), and their settings for whoever may change them. pdf_ref(kind, id) -> how its file is
    referenced (default: its page in the app)."""
    from .. import digest, monthly
    from ..models import DigestSettings, MonthlyReport, MonthlySettings, WeeklyDigest
    from ..permissions import role_name
    pdf_ref = pdf_ref or (lambda kind, pk: reverse("digest_file" if kind == "weekly" else "monthly_file", args=[pk]))
    limit = _as_int(limit, "limit") or 12
    if kind not in ("weekly", "monthly"):
        raise ApiError(400, "'kind' must be 'weekly' or 'monthly'")
    manage = user is None or can(user, "digest.edit")
    if kind == "weekly":
        ds = DigestSettings.get()
        if user is not None and not digest.may_see(user, ds):
            raise ApiError(403, "not allowed: the weekly report isn't sent to you")
        rows = WeeklyDigest.objects.select_related("created_by")[:limit]
        out = {"kind": kind, "results": [{"id": d.pk, "week_start": d.week_start, "created_at": d.created_at,
                                          "made_by": _user(d.created_by) or "on schedule", "summary": d.summary,
                                          "pdf": pdf_ref(kind, d.pk)} for d in rows]}
        if manage:
            out["settings"] = {"enabled": ds.enabled, "weekday": ds.weekday, "time": ds.send_time,
                               "reports": digest.kinds(ds), "sent_to_jobs": [role_name(r) for r in ds.roles or []],
                               "include_plan": ds.include_plan, "include_due": ds.include_due,
                               "include_approval": ds.include_approval,
                               "include_departments": ds.include_departments, "include_actions": ds.include_capa}
        return out
    ms = MonthlySettings.get()
    scope = Branch.objects.all() if user is None else monthly.branches_for(user, ms)
    if scope is None:
        raise ApiError(403, "not allowed: no monthly branch report is sent to you")
    rows = MonthlyReport.objects.filter(branch__in=scope).select_related("branch", "created_by")
    months = list(rows.values_list("month", flat=True).distinct().order_by("-month")[:limit])
    out = {"kind": kind, "results": [{"id": r.pk, "month": r.month, "branch": _branch(r.branch),
                                      "created_at": r.created_at, "made_by": _user(r.created_by) or "on schedule",
                                      "summary": r.summary, "pdf": pdf_ref(kind, r.pk)}
                                     for r in rows.filter(month__in=months)]}
    if manage:
        out["settings"] = {"enabled": ms.enabled, "day": ms.day, "time": ms.send_time,
                           "all_branches_to_jobs": [role_name(r) for r in ms.roles or []],
                           "own_branch_to_jobs": [role_name(r) for r in ms.branch_roles or []],
                           "summary_mode": ms.summary_mode, "summary_instructions": ms.summary_hint}
    return out


def periodic_file_for(bqs, kind, pk, user=None):
    """The PDF of one weekly / monthly report, for whoever may open it in the app."""
    from .. import digest, monthly
    from ..models import MonthlyReport, WeeklyDigest
    model, row = (WeeklyDigest if kind == "weekly" else MonthlyReport), None
    if user is None:
        row = model.objects.filter(pk=pk).first()
    elif kind == "weekly":
        row = model.objects.filter(pk=pk).first() if digest.may_see(user) else None
    elif (scope := monthly.branches_for(user)) is not None:
        row = model.objects.filter(pk=pk, branch__in=scope).first()
    if row is None or not row.pdf:
        raise ApiError(404, f"{kind} report {pk} not found")
    return row.pdf


# ---------------------------------------------------------------- people and jobs

def data_people(bqs, include_inactive=False, user=None):
    """Users: job, the manager job above, branches, permissions summary, Claude access, last seen, and who stands
    in for whom (delegations). Needs «المستخدمين: يشوف»."""
    from ..permissions import can_mcp, caps_of, caps_summary, role_name, role_of
    _need(user, "users.view")
    qs = get_user_model().objects.select_related("profile").prefetch_related("profile__branches").order_by(
        "-is_active", "first_name", "username")
    if not include_inactive:
        qs = qs.filter(is_active=True)
    people = []
    for u in qs:
        p = getattr(u, "profile", None)
        role = role_of(u)
        # a system admin's phone and code are on their user page, which only a system admin opens
        private = p if p and (role != "admin" or user is None or role_of(user) == "admin") else None
        all_b = bool(p and p.all_branches) or can(u, "view_all")
        people.append({
            "id": u.pk, "username": u.username, "name": _user(u), "active": u.is_active, "job": role,
            "job_label": role_name(role) if role else "", "phone": private.phone if private else "",
            "employee_code": private.employee_code if private else "",
            "branches": "all" if all_b else [b.name for b in p.branches.all()] if p else [],
            "own_permissions": bool(p and p.caps is not None), "claude_mcp": can_mcp(u),
            "permissions": caps_summary(caps_of(u)), "last_seen": p.last_seen if p else None,
            "doing": p.activity if p else "", "last_login": u.last_login})
    return {"count": len(people), "results": people, "delegations": delegation_rows(user)}


def data_jobs(bqs, user=None):
    """The organisation chart: every job (parents first, with depth), its permissions and the people in it.
    Needs «الوظائف والهيكل التنظيمي: يشوف»."""
    from ..accounts import _job_tree
    from ..permissions import LANDING_LABELS, roles
    _need(user, "jobs.view")
    codes = {r.pk: r.code for r in roles().values()}
    return {"results": [{
        "code": r["role"].code, "name": r["role"].name, "description": r["role"].help, "depth": r["depth"],
        "parent": codes.get(r["role"].parent_id),
        "home_page": LANDING_LABELS.get(r["home"], "") if r["home"] else "",
        "permissions": r["caps"], "people": [_user(m["u"]) for m in r["people"]]} for r in _job_tree()]}
