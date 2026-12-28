"""The complaints dashboard: the «💬 الشكاوى» tab of «اللوحة», beside quality and maintenance.

For a period (the same choices as the dashboard: this month, last 30 days …) and one branch or all of them:
how many complaints and how that compares with the period before, the compensation paid, what is still open,
the branches ranked by complaints, the complaints week by week, and what they were about (type, cause,
responsible, department, order channel), the compensation of each department, who paid the compensation (each department's cost centre, branches,
customer satisfaction), the drivers with the most complaints (drivers.py) and the customers who complained more than once, and when they happen (by_time.py). A complaint that couldn't be verified
(«ترضية عميل — شكوى غير مؤكدة») is left out of the branches' ranking.
Every number links to the complaints list with the same filter."""
import datetime

from django.db.models import Count, Sum
from django.shortcuts import render
from django.utils import timezone
from django.utils.http import urlencode

from .. import dashboard
from ..models import CARE_CENTRE, EMPLOYEE_PAYERS, Branch, company_paid
from ..permissions import allowed_branches, require
from .common import scoped
from . import by_time
from . import phone as phones
from .counts import _count_names, _count_rows, _dept_cost_rows
from .drivers import driver_rows
from .list_page import STAGES, _stage_q
from .tabs import tabs_context


def _period_counts(qs):
    """(complaints, compensation paid) of a queryset."""
    agg = qs.aggregate(n=Count("id"), cost=company_paid())
    return agg["n"], agg["cost"] or 0


def _change(now, before):
    """How `now` compares with `before`: {diff, pct, worse} (more complaints = worse); None with nothing before."""
    if not before:
        return None
    diff = now - before
    return {"diff": diff, "pct": round(abs(diff) * 100 / before), "worse": diff > 0, "same": diff == 0}


def _trend(qs, start, end):
    """Complaints per week (per month for a long period), with the bar heights."""
    buckets, unit = dashboard._buckets(start, end)
    days = dict(qs.values_list("date").annotate(n=Count("id")))
    for b in buckets:
        b["n"] = sum(n for d, n in days.items() if b["start"] <= d <= b["end"])
    top = max((b["n"] for b in buckets), default=0)
    for b in buckets:
        b["h"] = round(b["n"] * 100 / top) if top else 0
    return {"unit": unit, "buckets": buckets}


def _branch_rows(qs, branches, prev_qs):
    """Every branch with its complaints (the most first), compensation, still open and the change."""
    now = {r["branch_id"]: r for r in qs.values("branch_id").annotate(n=Count("id"), cost=company_paid())}
    before = dict(prev_qs.values_list("branch_id").annotate(n=Count("id")))
    still_open = dict(qs.exclude(_stage_q("done")).values_list("branch_id").annotate(n=Count("id")))
    top = max((r["n"] for r in now.values()), default=0)
    rows = []
    for b in branches:
        r = now.get(b.pk)
        if not r:
            continue
        rows.append({"branch": b, "n": r["n"], "cost": r["cost"] or 0, "open": still_open.get(b.pk, 0),
                     "width": round(r["n"] * 100 / top) if top else 0,
                     "change": _change(r["n"], before.get(b.pk, 0))})
    rows.sort(key=lambda r: -r["n"])
    quiet = [b for b in branches if b.pk not in now]
    return rows, quiet


def _charge_rows(qs):
    """Who paid the compensation: one row per department's cost centre, then branches, then customer satisfaction.
    What employees pay themselves isn't compensation paid: `_employees_pay`."""
    paid = qs.filter(comp_cost__gt=0)
    rows = [{"name": f"مركز تكلفة {r['department']}" if r["department"] else "مركز تكلفة (من غير إدارة)",
             "n": r["n"], "cost": r["cost"] or 0}
            for r in paid.filter(charge_to="dept").values("department").annotate(n=Count("id"), cost=Sum("comp_cost"))
            .order_by("-cost")]
    for key, name in (("branch", "تحميل على الفروع"), ("care", CARE_CENTRE)):
        agg = paid.filter(charge_to=key).aggregate(n=Count("id"), cost=Sum("comp_cost"))
        if agg["n"]:
            rows.append({"name": name, "n": agg["n"], "cost": agg["cost"] or 0, "key": key})
    top = max((r["cost"] for r in rows), default=0)
    for r in rows:
        r["width"] = round(r["cost"] * 100 / top) if top else 0
    return rows


def _employees_pay(qs):
    """What was charged to employees (delivery, call centre), kept out of the compensation paid: {n, cost}."""
    return qs.filter(charge_to__in=EMPLOYEE_PAYERS, comp_cost__gt=0).aggregate(n=Count("id"), cost=Sum("comp_cost"))


def numbers(user, shown, start, end, by=""):
    """Every number of the page for the complaints `user` sees on the branches `shown`, between the two dates (also
    given by the API: api_more/complaint_board.py). `by`: the time the hours are counted by."""
    every = scoped(user).filter(branch__in=shown)
    qs = every.filter(date__gte=start, date__lte=end)
    span = (end - start).days + 1
    prev_end = start - datetime.timedelta(days=1)
    prev_qs = every.filter(date__gte=prev_end - datetime.timedelta(days=span - 1), date__lte=prev_end)

    total, cost = _period_counts(qs)
    prev_total, prev_cost = _period_counts(prev_qs)
    # a complaint that couldn't be verified isn't counted against the branch
    rows, quiet = _branch_rows(qs.exclude(verified="no"), shown, prev_qs.exclude(verified="no"))
    return {
        "kpi": {"total": total, "cost": cost, "change": _change(total, prev_total), "prev_total": prev_total,
                "cost_change": _change(cost, prev_cost),
                "per_day": round(total / span, 1) if span else 0,
                "compensated": qs.filter(compensated=True).count(),
                "open": qs.exclude(_stage_q("done")).count(),
                "unverified": qs.filter(verified="no").count()},
        "stages": [(k, label, qs.filter(_stage_q(k)).count()) for k, label in STAGES],
        "rows": rows, "quiet": quiet,
        "trend": _trend(qs, start, end) if total else None,
        "by_time": by_time.analysis(qs, shown, start, end, by),
        "by_type": _count_rows(qs, "type"), "by_cause": _count_names(qs, "cause", "extra_causes")[:10],
        "by_root": _count_rows(qs.exclude(root_cause=""), "root_cause")[:10],
        "by_resp": _count_names(qs, "responsible", "extra_responsibles"), "by_dept": _count_rows(qs, "department"),
        "drivers": driver_rows(qs.exclude(verified="no"), 10),
        "by_channel": _count_rows(qs, "channel"), "by_charge": _charge_rows(qs),
        "employees_pay": _employees_pay(qs),
        "dept_cost": _dept_cost_rows(qs),
        "repeat": phones.repeat_customers(qs, 10, phones.sees_phone(user)),
    }


@require("complaint.view")
def complaint_dashboard(request):
    today = timezone.localdate()
    preset, start, end = dashboard.period(request.GET, today)
    branches = list(allowed_branches(request.user, Branch.objects.filter(type="sales", active=True)))
    chosen = request.GET.get("branch", "")
    branch = next((b for b in branches if str(b.pk) == chosen), None)
    data = numbers(request.user, [branch] if branch else branches, start, end, request.GET.get("by", ""))
    # the list with the same filter: every link on the page starts from it
    query = urlencode({"from": start.isoformat(), "to": end.isoformat(), **({"branch": branch.pk} if branch else {})})
    return render(request, "quality/complaints/dashboard.html", {
        **tabs_context(request.user, "dashboard"), **data,
        "preset": preset, "default_preset": dashboard.default_preset(), "presets": dashboard.PRESETS.items(),
        "start": start, "end": end, "branch_choices": branches, "branch": str(branch.pk) if branch else "",
        "query": query, "quiet": data["quiet"] if not branch else [],
    })
