"""The «الاعتماد» page: what is waiting, the corrective-action board per branch and per branch manager, and the
month's numbers."""
import datetime

from django.core.exceptions import PermissionDenied
from django.db.models import Count, Sum
from django.shortcuts import render
from django.utils import timezone

from .. import workflow
from ..models import (
    OPEN_STATUSES,
    Evaluation,
    report_types,
)
from ..permissions import can, report_cap, require, role_of
from . import dept_part

# ---------- follow-up page ----------

def _approves(user):
    """Approves a report seen by branch (the quality manager); a branch visit's managers don't count."""
    return any(can(user, report_cap(k, "approve")) for k, t in report_types().items() if not t.by_chain)


def open_reports(user):
    """(every report of the approval this person may see, the ones still open)."""
    visits = (workflow.scope_for(user, Evaluation.objects.exclude(status=""))
              .select_related("branch", "created_by").order_by("deadline", "-date"))
    return visits, list(visits.filter(status__in=OPEN_STATUSES))


def waiting_on(user, open_):
    """The reports among `open_` whose next step is this person's."""
    mine = []
    for e in open_:
        may = workflow.may_review_capa if e.status == "capa_review" else workflow.may_approve
        if e.status in ("pending", "capa_review") and may(user, e):
            mine.append(e)
        elif e.status in ("capa", "capa_returned") and workflow.may_write_capa(user, e):
            mine.append(e)
        elif e.status == "capa_ops" and workflow.may_ops_review(user, e):
            mine.append(e)
        elif e.status == "returned" and e.created_by_id in {p.pk for p in workflow.principals(user)}:
            mine.append(e)
    return mine


SHOW = ("all", "visits", "dept")   # the filter of «مطلوب منك»


@require("approvals.view", "dept_items.view")
def approvals(request):
    """«الاعتماد»: what waits on this user (visits and the departments' items), everything still open in their
    branches, the departments' items, the follow-up board and this month's numbers. A department's people (with
    «بنود الإدارات» but not «صفحة الاعتماد») see only their department's part."""
    user = request.user
    sees_visits = can(user, "approvals.view")
    dept = dept_part.part(user, request.GET, sees_visits)
    if not sees_visits and dept is None:
        raise PermissionDenied
    show = request.GET.get("show") if request.GET.get("show") in SHOW else "all"
    if not sees_visits:
        return render(request, "quality/approvals.html", {"dept": dept, "show": "dept", "mine": [], "groups": [],
                                                          "counts": _counts([], dept)})
    visits, open_ = open_reports(user)
    mine = waiting_on(user, open_)
    for e in open_:
        e.left = workflow.time_left_label(e.deadline) if e.deadline else ""
    period = request.GET.get("period", "month")
    period = period if period in dict(BOARD_PERIODS) else "month"
    groups = [(code, label, [e for e in open_ if e.status == code])
              for code, label in Evaluation._meta.get_field("status").choices if code in OPEN_STATUSES]
    board = _capa_board(visits, period) if _sees_board(user) else None
    if board and dept:
        board["depts"] = dept_part.board(user, board["since"])["rows"]
    return render(request, "quality/approvals.html", {
        "mine": mine, "groups": groups, "open_count": len(open_), "dept": dept, "show": show,
        "counts": _counts(mine, dept),
        "active_kinds": [t.name for k, t in report_types().items() if k != "quality" and workflow.active(k)],
        # the month's numbers (auto approvals, on-time actions, rejections per supervisor) are the quality manager's
        "stats": _month_stats(visits) if _approves(user) else None,
        "board": board,
        "can_settings": can(user, "approval_settings.view"),
    })


def _counts(mine, dept):
    """How many wait on this person: visits, departments' items and both (for «مطلوب منك» and its filter)."""
    items = len(dept["mine"]) if dept else 0
    return {"visits": len(mine), "dept": items, "all": len(mine) + items}


BOARD_PERIODS = [("month", "الشهر ده"), ("30", "آخر 30 يوم"), ("90", "آخر 90 يوم")]


def _sees_board(user):
    """The on-time board is for whoever follows the branches: the approvers (quality manager) and managers with
    jobs under theirs (operations, sector)."""
    from ..permissions import descendants
    role = role_of(user)
    return _approves(user) or role == "admin" or bool(role and descendants(role))


def _capa_board(visits, period):
    """Corrective actions per branch and per branch manager: how many reports needed one (approved in the
    period), sent in time / late / still late / not due yet, and how many items came with a cause and a photo."""
    today = timezone.localdate()
    start = today.replace(day=1) if period == "month" else today - datetime.timedelta(days=int(period) - 1)
    now = timezone.now()
    since = timezone.make_aware(datetime.datetime.combine(start, datetime.time.min))
    reports = (visits.filter(approved_at__gte=since, actions__isnull=False).distinct()
               .select_related("branch").prefetch_related("actions__photos", "actions__line"))
    pols, rows = {}, {}
    for e in reports:
        pol = pols.setdefault(e.kind, workflow.policy(e.kind))
        due = workflow.add_hours(e.approved_at, pol.capa_hours, pol)
        r = rows.setdefault(e.branch_id, {"branch": e.branch, "kind": e.kind, "total": 0, "on_time": 0, "late": 0,
                                          "open_late": 0, "missed": 0, "waiting": 0, "items": 0,
                                          "complete": 0})
        r["total"] += 1
        if e.capa_missed:   # closed without one: counted against the branch manager, never as waiting
            r["missed"] += 1
        elif e.capa_submitted_at:
            r["on_time" if e.capa_submitted_at <= due else "late"] += 1
            for a in e.actions.all():
                if a.dispute == "open" or (a.dispute == "accepted" and not a.line.problem) \
                        or a.mode == "dept":   # put on another department: no cause or photo asked of the branch
                    continue
                r["items"] += 1
                r["complete"] += bool(a.cause.strip() and a.fix_photos)
        elif now > due:
            r["open_late"] += 1
        else:
            r["waiting"] += 1
    managers = {}
    for r in rows.values():
        due = r["total"] - r["waiting"]
        r["pct"] = round(r["on_time"] * 100 / due) if due else None
        r["complete_pct"] = round(r["complete"] * 100 / r["items"]) if r["items"] else None
        people = workflow.branch_managers(r["branch"], pols.get(r["kind"]))
        r["managers"] = "، ".join(workflow.user_label(u) for u in people) or "—"
        for u in people:
            m = managers.setdefault(u.pk, {"name": workflow.user_label(u), "branches": [], "total": 0, "on_time": 0,
                                           "late": 0, "open_late": 0, "missed": 0, "waiting": 0, "items": 0,
                                           "complete": 0})
            m["branches"].append(r["branch"].name)
            for k in ("total", "on_time", "late", "open_late", "missed", "waiting", "items", "complete"):
                m[k] += r[k]
    for m in managers.values():
        due = m["total"] - m["waiting"]
        m["pct"] = round(m["on_time"] * 100 / due) if due else None
        m["complete_pct"] = round(m["complete"] * 100 / m["items"]) if m["items"] else None
    order = lambda r: (r["pct"] is None, r["pct"] if r["pct"] is not None else 0)  # noqa: E731  worst first
    return {"period": period, "periods": BOARD_PERIODS, "label": f"من {start:%Y-%m-%d}", "since": since,
            "branches": sorted(rows.values(), key=order), "managers": sorted(managers.values(), key=order)}


def _month_stats(visits):
    today = timezone.localdate()
    start = today.replace(day=1)
    month = visits.filter(date__gte=start, date__lte=today)
    pols = {}
    on_time = total = 0
    for e in month.filter(capa_submitted_at__isnull=False, approved_at__isnull=False):
        pol = pols.setdefault(e.kind, workflow.policy(e.kind))
        total += 1
        on_time += e.capa_submitted_at <= workflow.add_hours(e.approved_at, pol.capa_hours, pol)
    total += month.filter(capa_missed=True, capa_submitted_at__isnull=True).count()   # never sent: not in time
    by_sup = (month.filter(returns__gt=0).values("created_by__first_name", "created_by__username")
              .annotate(n=Sum("returns"), v=Count("id")).order_by("-n"))
    return {
        "label": f"{start:%Y-%m}",
        "visits": month.count(),
        "auto_approved": month.filter(auto_approved=True).count(),
        "auto_accepted": month.filter(capa_auto=True).count(),
        "capa_missed": month.filter(capa_missed=True).count(),
        "closed": month.filter(status="closed").count(),
        "escalated": month.filter(escalation__gte=2).count(),
        "capa_total": total, "capa_on_time": on_time,
        "capa_pct": round(on_time * 100 / total) if total else None,
        "by_supervisor": [{"name": r["created_by__first_name"] or r["created_by__username"] or "—",
                           "returns": r["n"], "visits": r["v"]} for r in by_sup],
    }
