"""«خطة الزيارات»: a manager plans the week (Saturday to Friday) for the people under them in the chart: who visits
which branch on which day, for which report. Each planned visit shows whether it happened: the report saved by that
person for that branch that day, or another day of that week. Everyone who fills reports in sees their own plan."""
import datetime

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from . import alerts, undo
from .general import current as general
from .insights import plan_compliance
from .models import WEEKDAYS, Branch, Evaluation, Notification, PlannedVisit, report_types, week_start
from .permissions import allowed_branches, can, can_fill, descendants, own_branches, role_of, working_branches
from .plan_priority import needs_visit
from . import plan_week


STATES = {
    "done": ("اتعملت", "good"),
    "other_day": ("اتعملت يوم تاني", "good"),
    "missed": ("متعملتش", "bad"),
    "today": ("النهارده", "mid"),
    "planned": ("مخططة", ""),
}


def plannable(user):
    """People this user may plan for: active, in a job under theirs in the chart, filling in at least one report.
    Empty for someone with nobody under them."""
    role = role_of(user)
    below = descendants(role) if role else []
    if not below:
        return []
    types = [t for t in report_types().values() if t.active]
    people = (get_user_model().objects.filter(is_active=True, profile__role__in=below)
              .select_related("profile").order_by("first_name", "username"))
    return [u for u in people if u.pk != user.pk and any(can_fill(u, t) for t in types)]


def fills_reports(user):
    return any(can_fill(user, t) for t in report_types().values())


def _week(value, today):
    try:
        day = datetime.date.fromisoformat(value or "")
    except ValueError:
        day = today
    return week_start(day)


def _reports(plans, start, end):
    out = {}
    if not plans:
        return out
    rows = (Evaluation.objects.filter(date__range=(start, end), created_by_id__in={p.assignee_id for p in plans},
                                      branch_id__in={p.branch_id for p in plans})
            .order_by("date").values_list("kind", "branch_id", "created_by_id", "date"))
    for kind, branch, user, date in rows:
        out.setdefault((kind, branch, user), []).append(date)
    return out


def state(p, when, today):
    if when == p.date:
        return "done"
    if when:
        return "other_day"
    if p.date < today:
        return "missed"
    return "today" if p.date == today else "planned"


def week_status(plans, start, today):
    """Each planned visit with its state: p.state, p.state_label, p.tone, p.done_date. A report counts for one
    planned visit only: the one planned that day first, then the others of that person, branch and report that
    week in date order (two planned visits to one branch need two reports)."""
    reports = _reports(plans, start, start + datetime.timedelta(days=6))
    groups = {}
    for p in plans:
        p.done_date = None
        groups.setdefault((p.kind, p.branch_id, p.assignee_id), []).append(p)
    for key, ps in groups.items():
        left = list(reports.get(key, []))
        for p in ps:
            if p.date in left:
                p.done_date = p.date
                left.remove(p.date)
        for p in sorted(ps, key=lambda p: p.date):
            if p.done_date is None and left:
                p.done_date = left.pop(0)
    for p in plans:
        p.state = state(p, p.done_date, today)
        p.state_label, p.tone = STATES[p.state]
    return plans


def counts(plans):
    n = len(plans)
    done = sum(1 for p in plans if p.state in ("done", "other_day"))
    missed = sum(1 for p in plans if p.state == "missed")
    return {"planned": n, "done": done, "missed": missed, "left": n - done - missed,
            "pct": round(done * 100 / n) if n else None}


def today_plan(user, today=None):
    """This person's planned visits for today (for the entry page)."""
    today = today or timezone.localdate()
    plans = list(PlannedVisit.objects.filter(assignee=user, date=today).select_related("branch"))
    return week_status(plans, week_start(today), today)


def plan(request):
    today = timezone.localdate()
    if not can(request.user, "plan.view"):
        raise PermissionDenied
    people = plannable(request.user) if can(request.user, "plan.edit") or can(request.user, "plan.delete") else []
    if not people and not fills_reports(request.user):
        raise PermissionDenied
    start = _week(request.GET.get("week") or request.POST.get("week"), today)
    if request.method == "POST":
        need = "plan.delete" if request.POST.get("kind") == "delete" else "plan.edit"
        if not people or not can(request.user, need):
            raise PermissionDenied
        _post(request, people, start)
        return redirect(reverse("plan") + f"?week={start.isoformat()}")

    end = start + datetime.timedelta(days=6)
    shown = people or [request.user]
    if people and request.GET.get("who", "").isdigit():
        shown = [u for u in people if str(u.pk) == request.GET["who"]] or people
    plans = list(PlannedVisit.objects.filter(date__range=(start, end), assignee__in=shown)
                 .select_related("branch", "assignee", "planned_by"))
    week_status(plans, start, today)
    days = [start + datetime.timedelta(days=i) for i in range(7)]
    types = report_types()
    branches = working_branches(shown) if people else {}
    rows = []
    for u in shown:
        mine = [p for p in plans if p.assignee_id == u.pk]
        for p in mine:
            p.t = types.get(p.kind)
        rows.append({"u": u, "days": [{"date": d, "name": WEEKDAYS[d.weekday()], "today": d == today,
                                       "plans": [p for p in mine if p.date == d]} for d in days],
                     "c": counts(mine),
                     "branches": branches.get(u.pk, []),
                     "kinds": [t for t in types.values() if can_fill(u, t)] if people else []})
    # «الفروع اللي محتاجة زيارة» (plan_priority.py), for whoever plans, and a week made from them (plan_week.py)
    needs = needs_visit(allowed_branches(request.user, Branch.objects.filter(active=True)), today, request.user) if people else []
    proposed = plan_week.suggest(people, needs, start, today) if can(request.user, "plan.edit") else []
    return render(request, "quality/plan.html", {
        "start": start, "end": end, "days": [{"date": d, "name": WEEKDAYS[d.weekday()], "today": d == today}
                                             for d in days],
        "prev": start - datetime.timedelta(days=7), "next": start + datetime.timedelta(days=7),
        "this_week": week_start(today), "rows": rows, "total": counts(plans), "planner": bool(people),
        "people": people, "who": request.GET.get("who", ""), "types": types,
        "kinds": [t for t in types.values() if t.active and any(can_fill(u, t) for u in people)],
        "branches": allowed_branches(request.user, Branch.objects.filter(active=True)), "states": STATES,
        # «الالتزام بالخطة»: the last «plan_days» of «الإعدادات العامة» (4 weeks at first)
        "compliance": plan_compliance(today - datetime.timedelta(days=general().plan_days - 1), today, today, shown),
        "compliance_days": general().plan_days,
        "needs_visit": needs, "proposed": proposed, "proposed_days": plan_week.day_choices(start, today),
        "has_last_week": bool(people) and PlannedVisit.objects.filter(
            date__range=(start - datetime.timedelta(days=7), start - datetime.timedelta(days=1)),
            assignee__in=people).exists(),
    })


def _post(request, people, start):
    by_pk = {u.pk: u for u in people}
    action = request.POST.get("kind")
    if action == "delete":
        p = PlannedVisit.objects.filter(pk=request.POST.get("id"), assignee__in=people).first()
        if p:
            p.delete()
            undo.deleted(request, f"اتشالت زيارة {p.branch.name} من الخطة.")
        return
    if action == "copy":
        return _copy(request, people, start)
    if action == "suggested":
        return plan_week.save(request, people, start, timezone.localdate())
    who = by_pk.get(int(request.POST["who"])) if request.POST.get("who", "").isdigit() else None
    t = report_types().get(request.POST.get("report") or "quality")
    if who is None or t is None or not can_fill(who, t):
        messages.error(request, "اختار مشرف وتقرير بيعمله.")
        return
    allowed = {b.pk: b for b in own_branches(who, Branch.objects.filter(active=True))}
    branches = [allowed[int(x)] for x in request.POST.getlist("branch") if x.isdigit() and int(x) in allowed]
    days = sorted({start + datetime.timedelta(days=int(x)) for x in request.POST.getlist("day")
                   if x.isdigit() and int(x) < 7})
    if not branches or not days:
        messages.error(request, "اختار فرع ويوم على الأقل (من الفروع المسموحة للمشرف ده).")
        return
    note = " ".join(request.POST.get("note", "").split())[:200]
    added = _add(request.user, who, t, [(d, b) for d in days for b in branches], note)
    if added:
        _tell(who, added, start)
        messages.success(request, f"اتضاف {len(added)} زيارة لـ {who.first_name or who.username}.")
    else:
        messages.info(request, "الزيارات دي موجودة في الخطة قبل كده.")


def _add(planner, who, t, pairs, note=""):
    added = []
    for day, branch in pairs:
        try:
            with transaction.atomic():
                added.append(PlannedVisit.objects.create(date=day, branch=branch, assignee=who, kind=t.key,
                                                         note=note, planned_by=planner))
        except IntegrityError:   # already in the plan
            pass
    return added


def _tell(who, added, start):
    t = report_types().get(added[0].kind)
    items = "، ".join(f"{p.branch.name} ({WEEKDAYS[p.date.weekday()]} {p.date:%d/%m})" for p in added[:6])
    more = f" و{len(added) - 6} غيرهم" if len(added) > 6 else ""
    text = alerts.text("plan.added", التقرير=t.name if t else "", الزيارات=items + more)
    if text:
        Notification.objects.create(user=who, url=reverse("plan") + f"?week={start.isoformat()}", text=text[:300])


def _copy(request, people, start):
    """Last week's plan for these people, on the same weekdays of this week (what's already there stays)."""
    prev = list(PlannedVisit.objects.filter(
        date__range=(start - datetime.timedelta(days=7), start - datetime.timedelta(days=1)),
        assignee__in=people).select_related("branch", "assignee"))
    types = report_types()
    by_who = {}
    for p in prev:
        t = types.get(p.kind)
        if t is None or not t.active or not p.branch.active:
            continue
        new = _add(request.user, p.assignee, t, [(p.date + datetime.timedelta(days=7), p.branch)], p.note)
        by_who.setdefault(p.assignee, []).extend(new)
    n = 0
    for who, added in by_who.items():
        if added:
            _tell(who, added, start)
            n += len(added)
    if n:
        messages.success(request, f"اتنسخ {n} زيارة من الأسبوع اللي فات.")
    else:
        messages.info(request, "مفيش حاجة جديدة تتنسخ: خطة الأسبوع اللي فات موجودة هنا قبل كده.")


def week_summary(start, people=None):
    """For the weekly report: per person, planned / done / missed that week."""
    end = start + datetime.timedelta(days=6)
    qs = PlannedVisit.objects.filter(date__range=(start, end)).select_related("branch", "assignee")
    if people is not None:
        qs = qs.filter(assignee__in=people)
    plans = week_status(list(qs), start, max(timezone.localdate(), end + datetime.timedelta(days=1)))
    rows = {}
    for p in plans:
        rows.setdefault(p.assignee, []).append(p)
    out = [{"u": u, "c": counts(ps), "missed": [p for p in ps if p.state == "missed"]}
           for u, ps in sorted(rows.items(), key=lambda kv: kv[0].first_name or kv[0].username)]
    return {"rows": out, "total": counts(plans)}

