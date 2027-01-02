"""Reports not done on time, and planned visits that didn't happen.

Each report type seen by branch may have a due time (from «الفروع والبنود»): a daily one by a time on its days, a
weekly one by a time on a day of its week (the maintenance report: Thursday). Once that time passes, the branches
that should have one (active, with items of that report for their type) and still don't are told once: to whoever
fills that report in for the branch (its supervisor) and the managers above them in the chart who have the
«الفروع اللي لسه معملتش» permission (due_watch); the dashboard panel of the same name needs it too. A branch nobody is
assigned to goes to those who fill the report in for every branch.

A planned visit (see plans.py) whose day passed with nothing saved is told once to its supervisor and whoever
planned it.

There's no scheduler: the requests of whoever is using the app run this at most once a minute (presence middleware),
a ReminderSent row marks each round as sent and a unique key stops two requests from sending it twice."""
import datetime
import time

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from .models import (Branch, Evaluation, ItemScope, Notification, PlannedVisit, ReminderSent, report_types,
                     week_start)
from . import alerts
from .permissions import can, can_fill, managers_of, role_of

_sent = set()   # rounds this process already knows were sent, so most requests skip the database


def expected_branches(t, branches=None):
    """Active branches that should have report `t`: those whose type has items of it."""
    types = set(ItemScope.objects.filter(item__kind=t.key, item__active=True).values_list("location_type", flat=True))
    qs = Branch.objects.filter(active=True, type__in=types) if branches is None else \
        [b for b in branches if b.active and b.type in types]
    return list(qs)


def done_branch_ids(t, day):
    qs = Evaluation.objects.filter(kind=t.key)
    qs = qs.filter(week_start=week_start(day)) if t.weekly else qs.filter(date=day)
    return set(qs.values_list("branch_id", flat=True))


def missing(t, day, branches=None):
    """Branches that should have report `t` for `day` (its day, or its week) and don't."""
    done = done_branch_ids(t, day)
    return [b for b in expected_branches(t, branches) if b.pk not in done]


def due_today(user, branches, now=None):
    """For the dashboard: per report type due today (or this week), the branches of `branches` without it yet.
    [{"t": ReportType, "due": datetime, "late": bool, "missing": [Branch], "expected": n}]"""
    now = timezone.localtime(now or timezone.now())
    today = now.date()
    branches = list(branches)
    out = []
    for t in report_types().values():
        due = t.due_at(today) if t.active else None
        if due is None:
            continue
        expected = expected_branches(t, branches)
        if not expected:
            continue
        done = done_branch_ids(t, today)
        out.append({"t": t, "due": due, "late": now >= due, "expected": len(expected),
                    "missing": [b for b in expected if b.pk not in done]})
    return out


def _fillers(t):
    """People who fill in report `t`: ({branch_id: [user]} for those assigned to branches, [those with every branch])."""
    by_branch, everywhere = {}, []
    for u in get_user_model().objects.filter(is_active=True).select_related("profile").prefetch_related(
            "profile__branches"):
        if role_of(u) is None or not can_fill(u, t):
            continue
        p = getattr(u, "profile", None)
        if can(u, "view_all") or u.is_superuser or (p and p.all_branches):
            everywhere.append(u)
            continue
        for b in (p.branches.all() if p else []):
            by_branch.setdefault(b.pk, []).append(u)
    return by_branch, everywhere


def _tell(t, branches, when):
    """One notification per person: their branches of `branches` that still don't have report `t`."""
    if not alerts.is_on("reports.due"):
        return 0
    by_branch, everywhere = _fillers(t)
    mine, managed, users = {}, {}, {}
    for b in branches:
        fillers = by_branch.get(b.pk) or everywhere
        for u in fillers:
            users[u.pk] = u
            mine.setdefault(u.pk, []).append(b.name)
            for m in managers_of(u):
                if not can(m, "due_watch.view"):
                    continue
                users[m.pk] = m
                managed.setdefault(m.pk, {}).setdefault(b.name, u.first_name or u.username)
    entry = reverse("entry") + (f"?report={t.key}" if t.key != "quality" else "")
    dash = reverse("dashboard")
    notes = []
    for pk, u in users.items():
        names = list(dict.fromkeys(mine.get(pk, []) + [n for n in managed.get(pk, {}) if n not in mine.get(pk, [])]))
        shown = "، ".join(names[:8]) + (f" و{len(names) - 8} غيرهم" if len(names) > 8 else "")
        text = alerts.text("reports.due", التقرير=t.name, إمتى=when, العدد=len(names), الفروع=shown)
        notes.append(Notification(user=u, text=text[:300], url=entry if pk in mine else dash))
    Notification.objects.bulk_create(notes)
    return len(notes)


def _once(key, send):
    if key in _sent:
        return 0
    if ReminderSent.objects.filter(key=key).exists():
        _sent.add(key)
        return 0
    try:
        with transaction.atomic():
            ReminderSent.objects.create(key=key)
            sent = send()
    except IntegrityError:   # another request is sending it right now
        sent = 0
    _sent.add(key)
    return sent


def due_reminders(now=None, force=False):
    """Tell about every report type whose due time passed today (or this week) without it. Returns how many
    notifications went out."""
    if not (force or getattr(settings, "REMINDERS_ENABLED", True)):
        return 0
    now = timezone.localtime(now or timezone.now())
    today = now.date()
    sent = 0
    for t in report_types().values():
        due = t.due_at(today) if t.active else None
        if due is None or now < due:
            continue
        period = week_start(today) if t.weekly else today
        when = "الأسبوع ده" if t.weekly else "النهارده"
        sent += _once(f"due:{t.key}:{period.isoformat()}",
                      lambda t=t, when=when: (lambda gone: _tell(t, gone, when) if gone else 0)(missing(t, today)))
    return sent


def maintenance_reminder(today=None, force=False):
    """The weekly maintenance round on its own (kept for older callers): as if checked at the end of `today`."""
    today = today or timezone.localdate()
    now = timezone.make_aware(datetime.datetime.combine(today, datetime.time(23, 59)))
    t = report_types().get("maintenance")
    if t is None or not (force or getattr(settings, "REMINDERS_ENABLED", True)):
        return 0
    due = t.due_at(today)
    if due is None or now < due:
        return 0
    return _once(f"due:maintenance:{week_start(today).isoformat()}",
                 lambda: (lambda gone: _tell(t, gone, "الأسبوع ده") if gone else 0)(missing(t, today)))


def missed_plans(today=None, force=False):
    """Planned visits whose day passed with no report saved: told once to the supervisor and whoever planned it."""
    if not (force or getattr(settings, "REMINDERS_ENABLED", True)):
        return 0
    from .plans import week_status
    today = today or timezone.localdate()
    late = list(PlannedVisit.objects.filter(date__lt=today, date__gte=today - datetime.timedelta(days=7),
                                            missed_sent=False).select_related("branch", "assignee", "planned_by"))
    notes = []
    for start in sorted({week_start(p.date) for p in late}):
        # the whole week of these people, so each report counts for one planned visit
        week = list(PlannedVisit.objects.filter(date__range=(start, start + datetime.timedelta(days=6)),
                                                assignee_id__in={p.assignee_id for p in late})
                    .select_related("branch", "assignee", "planned_by"))
        for p in week_status(week, start, today):
            if p.missed_sent or p.date >= today:
                continue
            if p.state != "missed":
                PlannedVisit.objects.filter(pk=p.pk).update(missed_sent=True)
                continue
            if PlannedVisit.objects.filter(pk=p.pk, missed_sent=False).update(missed_sent=True) != 1:
                continue   # another request took it
            notes += _missed_notes(p)
    Notification.objects.bulk_create(notes)
    return len(notes)


def _missed_notes(p):
    t = report_types().get(p.kind)
    what = t.name if t else p.kind
    day = f"{p.date:%d/%m}"
    url = reverse("plan") + f"?week={week_start(p.date).isoformat()}"
    out = []
    text = alerts.text("plan.missed", الفرع=p.branch.name, التقرير=what, اليوم=day)
    if p.assignee.is_active and text:
        out.append(Notification(user=p.assignee, url=url, text=text[:300]))
    who = p.assignee.first_name or p.assignee.username
    text = alerts.text("plan.missed_planner", المشرف=who, الفرع=p.branch.name, التقرير=what, اليوم=day)
    if p.planned_by and p.planned_by.is_active and p.planned_by_id != p.assignee_id and text:
        out.append(Notification(user=p.planned_by, url=url, text=text[:300]))
    return out


_last = {"at": 0.0}


def run_soon():
    """Every round above, plus the weekly and monthly reports the early warnings, the late claims the bread orders and the products that ran out, at most
    once a minute per process (from the presence middleware).
    Never breaks a page: a failure is logged and the next minute tries again."""
    if time.monotonic() - _last["at"] < 60:
        return
    _last["at"] = time.monotonic()
    import logging
    for job in (due_reminders, missed_plans):
        try:
            job()
        except Exception:
            logging.getLogger(__name__).exception("reminders: %s failed", job.__name__)
    try:
        from .digest import send_soon
        send_soon()
    except Exception:
        logging.getLogger(__name__).exception("weekly report failed")
    try:
        from .monthly import send_soon as monthly_soon
        monthly_soon()
    except Exception:
        logging.getLogger(__name__).exception("monthly reports failed")
    try:
        from .early import check_soon
        check_soon()
    except Exception:
        logging.getLogger(__name__).exception("early warnings failed")
    try:
        from .absent import check_soon as absent_soon
        absent_soon()
    except Exception:
        logging.getLogger(__name__).exception("absent accounts failed")
    try:
        from .claims import sweep
        if getattr(settings, "REMINDERS_ENABLED", True):
            sweep()
    except Exception:
        logging.getLogger(__name__).exception("late claims failed")
    try:
        from .bakery import close_due, remind_due
        if getattr(settings, "REMINDERS_ENABLED", True):
            close_due()
            remind_due()
    except Exception:
        logging.getLogger(__name__).exception("bread orders: closing or reminding failed")
    try:
        from .stockouts import end_due
        if getattr(settings, "REMINDERS_ENABLED", True):
            end_due()
    except Exception:
        logging.getLogger(__name__).exception("products that ran out: ending failed")
    try:
        from .hr import sync_soon
        sync_soon()
    except Exception:
        logging.getLogger(__name__).exception("copying the HR system's employees failed")
    try:
        from .errors import tidy as tidy_errors
        tidy_errors()
    except Exception:
        logging.getLogger(__name__).exception("old errors: tidy failed")
    try:
        from .exports import tidy
        tidy()
    except Exception:
        logging.getLogger(__name__).exception("background reports: tidy failed")
