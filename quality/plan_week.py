"""«الخطة المقترحة للأسبوع» on the visit plan: a week of quality visits made from «الفروع اللي محتاجة زيارة»
(plan_priority.py), which the planner checks, changes and adds. Nothing is planned until they press the button.

Each branch gets up to «plan_per_branch» visits, the neediest first and on the earliest days, and its next ones as far
from the others as the week allows. A supervisor gets up to «plan_per_day» a day, only for their own branches, and
not on the days off. What is already in the plan counts. Both numbers are in «الإعدادات العامة»."""
import datetime

from django.contrib import messages

from .general import current as general
from .models import WEEKDAYS, Branch, PlannedVisit, report_types
from .permissions import can_fill, own_branches
from .workflow import weekend

KIND = "quality"   # the needs are worked out from the quality visits


def _fillers(people):
    """[(supervisor, {ids of their branches})] of those who fill in the quality report."""
    t = report_types().get(KIND)
    if t is None or not t.active:
        return []
    active = Branch.objects.filter(active=True)
    return [(u, {b.pk for b in own_branches(u, active)}) for u in people if can_fill(u, t)]


def _best(branch, days, fillers, load, taken, per_day):
    """The free (day, supervisor) that suits this branch most, or None."""
    others = [d for b, d in taken if b == branch.pk]
    free = []
    for day in days:
        if day in others:
            continue
        apart = min((abs((day - d).days) for d in others), default=0)
        for u, mine in fillers:
            if branch.pk in mine and load.get((u.pk, day), 0) < per_day:
                week = sum(n for (pk, _), n in load.items() if pk == u.pk)
                free.append((-apart, day, week, u.pk, u))
    if not free:
        return None
    _, day, _, _, u = min(free, key=lambda x: x[:4])
    return day, u


def suggest(people, needs, start, today):
    """The proposed visits of the week that starts on `start`: [{branch, why, day (0-6), date, who, people}], by
    date. `needs`: the rows of plan_priority.needs_visit."""
    g, off = general(), weekend()
    week = [start + datetime.timedelta(days=i) for i in range(7)]
    days = [d for d in week if d >= today and d.weekday() not in off]
    fillers = _fillers(people)
    if not days or not fillers or not needs:
        return []
    load, taken = {}, set()
    for p in PlannedVisit.objects.filter(date__range=(week[0], week[-1])):
        load[(p.assignee_id, p.date)] = load.get((p.assignee_id, p.date), 0) + 1
        if p.kind == KIND:
            taken.add((p.branch_id, p.date))
    out = []
    for turn in range(g.plan_per_branch):   # every branch once, then every branch a second time …
        for need in needs:
            branch = need["branch"]
            if sum(1 for b, _ in taken if b == branch.pk) > turn:
                continue
            best = _best(branch, days, fillers, load, taken, g.plan_per_day)
            if best is None:
                continue
            day, u = best
            taken.add((branch.pk, day))
            load[(u.pk, day)] = load.get((u.pk, day), 0) + 1
            out.append({"branch": branch, "why": need["why"], "day": (day - start).days, "date": day, "who": u,
                        "people": [f for f, mine in fillers if branch.pk in mine]})
    return sorted(out, key=lambda r: (r["date"], r["branch"].name))


def day_choices(start, today):
    """The days of the week a proposed visit may be moved to: [(0-6, name, date)]."""
    week = [start + datetime.timedelta(days=i) for i in range(7)]
    return [(i, WEEKDAYS[d.weekday()], d) for i, d in enumerate(week) if d >= today]


def save(request, people, start, today):
    """Adds the ticked rows (`pick` = the row's number; branch_N, day_N, who_N) and tells each supervisor once."""
    from .plans import _add, _tell   # plans.py uses this file
    fillers = {str(u.pk): (u, mine) for u, mine in _fillers(people)}
    branches = {str(b.pk): b for b in Branch.objects.filter(active=True)}
    days = {str(i): d for i, _, d in day_choices(start, today)}
    wanted = {}
    for n in request.POST.getlist("pick"):
        who, mine = fillers.get(request.POST.get(f"who_{n}", ""), (None, ()))
        branch = branches.get(request.POST.get(f"branch_{n}", ""))
        day = days.get(request.POST.get(f"day_{n}", ""))
        if who is None or branch is None or day is None or branch.pk not in mine:
            messages.error(request, "فيه زيارة مااتضافتش: الفرع مش من فروع المشرف، أو اليوم عدّى.")
            continue
        wanted.setdefault(who, []).append((day, branch))
    total = 0
    for who, pairs in wanted.items():
        added = _add(request.user, who, report_types()[KIND], sorted(pairs, key=lambda p: p[0]))
        if added:
            _tell(who, added, start)
            total += len(added)
    if total:
        messages.success(request, f"اتضاف {total} زيارة من الخطة المقترحة.")
    else:
        messages.info(request, "مفيش زيارات جديدة اتضافت.")
