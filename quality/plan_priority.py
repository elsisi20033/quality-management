"""«الفروع اللي محتاجة زيارة» on the visit plan: the branches that need a quality visit most, so the planner starts
with them. Each branch gets points for:

- each problem of its last visit that was also a problem in the visit before (a recurring problem);
- each customer complaint in the last «plan_days» days;
- each 10% its last visit was under 100%;
- each week since its last visit (a branch with no visit in the last 6 months counts as 26 weeks).

How much each reason weighs, and how many branches are shown, are in «الإعدادات العامة» (plan_w_* and plan_suggest);
the reasons are listed next to each branch."""
import datetime
from decimal import Decimal

from django.db.models import Count

from .dashboard import load_visits
from .general import current as general
from .models import Complaint
from .permissions import branch_kinds_seen, can, unapproved_hidden

LOOK_BACK_DAYS = 182      # visits older than this aren't read
NO_VISIT_WEEKS = 26       # a branch with no visit in that time counts as this many weeks


def _by_branch(visits):
    """{branch id: [visit, …]} newest first."""
    out = {}
    for v in visits:
        out.setdefault(v["branch"], []).append(v)
    for vs in out.values():
        vs.sort(key=lambda v: (v["date"], v["id"]), reverse=True)
    return out


def recurring_count(last, before):
    """Problems of the last visit that were problems in the visit before it too."""
    if before is None:
        return 0
    old = {l["key"] for l in before["lines"] if l["problem"]}
    return sum(1 for l in last["lines"] if l["problem"] and l["key"] in old)


def complaint_counts(branch_ids, since, today):
    rows = (Complaint.objects.filter(branch_id__in=branch_ids, date__gte=since, date__lte=today)
            .values_list("branch_id").annotate(n=Count("id")))
    return dict(rows)


def score_branch(branch, visits, complaints, today, g):
    """The points of one branch and the reasons, as {"branch", "score", "why": [text …]}."""
    why, score = [], 0
    last = visits[0] if visits else None
    if last:
        recurring = recurring_count(last, visits[1] if len(visits) > 1 else None)
        weeks = (today - last["date"]).days // 7
        missing = max(Decimal("100") - last["pct"], Decimal("0"))
        if recurring:
            score += recurring * g.plan_w_recurring
            why.append(f"{recurring} مشكلة متكررة")
        if missing >= 10:
            score += int(missing // 10) * g.plan_w_grade
            why.append(f"آخر زيارة \u2066{last['pct']}%\u2069")
    else:
        weeks = NO_VISIT_WEEKS
    if complaints:
        score += complaints * g.plan_w_complaint
        why.append(f"{complaints} شكوى")
    if weeks:
        score += weeks * g.plan_w_days
        why.append("مفيش زيارة من أكتر من 6 شهور" if last is None else f"آخر زيارة من {weeks} أسبوع")
    return {"branch": branch, "score": score, "why": why, "last": last["date"] if last else None}


def needs_visit(branches, today, user):
    """The branches (from `branches`) that need a visit most, best first, or [] when switched off. Only from what `user`
    may see: nothing without the quality report, and no complaints without theirs."""
    g = general()
    branches = list(branches)
    if not g.plan_suggest or not branches or "quality" not in branch_kinds_seen(user):
        return []
    ids = [b.pk for b in branches]
    visits = _by_branch(load_visits(ids, today - datetime.timedelta(days=LOOK_BACK_DAYS), today,
                                    hide=unapproved_hidden(user)))
    complaints = {}
    if can(user, "complaint.view"):
        complaints = complaint_counts(ids, today - datetime.timedelta(days=g.plan_days - 1), today)
    rows = [score_branch(b, visits.get(b.pk, []), complaints.get(b.pk, 0), today, g) for b in branches]
    rows = [r for r in rows if r["score"] > 0]
    rows.sort(key=lambda r: (-r["score"], r["branch"].name))
    return rows[:g.plan_suggest]
