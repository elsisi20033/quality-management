"""«اتعمل ولا لأ» on the dashboard: was the report chosen in the tabs done on each branch every day (a daily report) or
every week (a weekly one), and which days / weeks were missed.

- Each report type has a switch for this card in its settings («الفروع والبنود», ReportType.follow).
- A branch is expected to have the report when the report has items for its kind of branch (reminders.expected_branches),
  on the report's own days when it has some (ReportType.due_days).
- Counting starts from the first report of that type ever made, so the days before it existed aren't «missed».
- Today (or this week) isn't missed while it isn't over: it is «waiting».
- A report counts as done whoever made it, even one this person may not open; only the ones they may open are links.

How many days / weeks are drawn per branch is in «الإعدادات العامة» (dash_days)."""
import datetime

from django.db.models import Min

from .general import current
from .models import WEEKDAYS, Evaluation, rtype, week_start
from .permissions import scope_reports
from .reminders import expected_branches


def dashboard_card(user, data):
    """The card for the dashboard's report, period and branches, or None when it has nothing to show:
    {"weekly", "now", "now_done", "rows": [{"branch", "cells", "older", "done", "missed", "total", "now"}]}."""
    t = rtype(data["report"])
    if not t.follow or not t.active:
        return None
    chosen = [b for b in data["branch_choices"] if b.pk in set(data["branch_ids"])]
    branches = expected_branches(t, chosen)
    if not branches:
        return None
    today = data["today"]
    slots = _slots(t, data["start"], min(data["end"], today), today)
    if not slots:
        return None
    done = _done(user, t, branches, slots)
    now = _slot(t, today)
    rows = [_row(b, slots, done, now) for b in branches]
    rows.sort(key=lambda r: (-r["missed"], r["branch"].order, r["branch"].name))   # the most missed first
    has_now = now in slots
    return {"weekly": t.weekly, "rows": rows, "now": now if has_now else None,
            "now_end": now + datetime.timedelta(days=6), "expected": len(rows),
            "now_done": sum(1 for r in rows if r["now"] and r["now"]["state"] == "done"),
            "since": slots[0], "shown": min(len(slots), current().dash_days), "slots": len(slots)}


def _slot(t, day):
    """What a report on `day` counts for: the day itself, or the Saturday its week starts on."""
    return week_start(day) if t.weekly else day


def _slots(t, start, end, today):
    """The days (or the weeks' Saturdays) the report was expected on between `start` and `end`, oldest first."""
    first = Evaluation.objects.filter(kind=t.key).aggregate(d=Min("date"))["d"] or today
    day, last = _slot(t, max(start, first)), end
    out = []
    while day <= last:
        if t.weekly or not t.due_days or day.weekday() in t.due_days:
            out.append(day)
        day += datetime.timedelta(days=7 if t.weekly else 1)
    return out


def _done(user, t, branches, slots):
    """{(branch id, slot): {"date", "id"}} of the reports made; `id` is None for one this person may not open."""
    last = slots[-1] + datetime.timedelta(days=6 if t.weekly else 0)
    made = Evaluation.objects.filter(kind=t.key, branch__in=branches, date__gte=slots[0], date__lte=last)
    open_ids = set(scope_reports(user, made).values_list("pk", flat=True))
    out = {}
    for pk, branch_id, date in made.order_by("date", "pk").values_list("pk", "branch_id", "date"):
        found = out.setdefault((branch_id, _slot(t, date)), {"date": date, "id": None})
        if found["id"] is None and pk in open_ids:
            found["id"] = pk
    return out


def _row(branch, slots, done, now):
    """One branch: its days / weeks, how many were done and missed, and its state today / this week."""
    cells = []
    for slot in slots:
        report = done.get((branch.pk, slot))
        state = "done" if report else "waiting" if slot == now else "missed"
        cells.append({"day": slot, "name": WEEKDAYS[slot.weekday()], "state": state, "report": report})
    made = sum(1 for c in cells if c["state"] == "done")
    missed = sum(1 for c in cells if c["state"] == "missed")
    return {"branch": branch, "cells": cells[-current().dash_days:], "done": made, "missed": missed,
            "total": made + missed, "now": cells[-1] if slots[-1] == now else None}
