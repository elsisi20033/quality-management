"""Counting complaints by one of their names (type, cause, responsible, department …), with the compensation paid and
the width of each bar: what the charts of the complaints dashboard (dashboard_page.py) and the API show."""
from django.db.models import Count

from ..models import EMPLOYEE_PAYERS, company_paid


def _count_rows(qs, field):
    """How many complaints each name of `field` has (the most first): {name, value (the name as saved, "" for none: no
    link), n, cost, width (bar)}."""
    rows = list(qs.values(field).annotate(n=Count("id"), cost=company_paid()).order_by("-n"))
    top = rows[0]["n"] if rows else 0
    return [{"name": r[field] or "—", "value": r[field], "n": r["n"], "cost": r["cost"] or 0,
             "width": round(r["n"] * 100 / top) if top else 0} for r in rows]


def _count_names(qs, field, extra_field):
    """Like `_count_rows`, for the cause or the responsible: a complaint with more than one (its `extra_field`) is
    counted once for each of them."""
    counts = {r[field]: [r["n"], r["cost"] or 0]
              for r in qs.values(field).annotate(n=Count("id"), cost=company_paid())}
    for names, cost in qs.exclude(**{extra_field: []}).annotate(paid=company_paid()).values_list(extra_field, "paid"):
        for name in names or []:
            row = counts.setdefault(name, [0, 0])
            row[0] += 1
            row[1] += cost or 0
    rows = sorted(counts.items(), key=lambda kv: -kv[1][0])
    top = rows[0][1][0] if rows else 0
    return [{"name": name or "—", "value": name, "n": n, "cost": cost, "width": round(n * 100 / top) if top else 0}
            for name, (n, cost) in rows]


def _dept_cost_rows(qs):
    """The compensation paid for each responsible department (the most first): {name, n (complaints that were
    compensated), dept (the department's name, "" for none: no link), cost, share (% of all the compensation), width (bar)}. Whoever the cost was later charged to, except an
    employee: the company didn't pay that."""
    rows = list(qs.filter(comp_cost__gt=0).exclude(charge_to__in=EMPLOYEE_PAYERS).values("department")
                .annotate(n=Count("id"), cost=company_paid()).order_by("-cost"))
    total = sum(r["cost"] for r in rows)
    top = rows[0]["cost"] if rows else 0
    return [{"name": r["department"] or "—", "dept": r["department"], "n": r["n"], "cost": r["cost"],
             "share": round(r["cost"] * 100 / total) if total else 0,
             "width": round(r["cost"] * 100 / top) if top else 0} for r in rows]
