"""Who of the HR system's employees is on leave today, and who stopped coming («منقطع»). The HR system has no such mark:
it is worked out from its days of attendance."""
import datetime

from .client import NotAllowed, get_all

ABSENT = "A"
NOT_WORK_DAYS = ("O", "H")   # a day off or a holiday neither counts as absence nor ends it
EXTRA_DAYS = 10              # looked back over the days asked for, to pass over days off


def on_leave(settings, today):
    """The ids of the employees with an approved leave today. None: the key may not see the leaves."""
    day = today.isoformat()
    try:
        rows = get_all(settings, "leaves", status="approved", **{"from": day, "to": day})
    except NotAllowed:
        return None
    return {row["employee"]["id"] for row in rows}


def stopped_coming(settings, today):
    """The ids of the employees whose last `absent_days` work days are all absence. None: the key may not see the
    attendance."""
    start = today - datetime.timedelta(days=settings.absent_days + EXTRA_DAYS)
    try:
        rows = get_all(settings, "attendance", **{"from": start.isoformat(), "to": today.isoformat()})
    except NotAllowed:
        return None
    days = {}
    for row in rows:
        days.setdefault(row["employee"]["id"], {})[row["date"]] = row["status"]
    return {pk for pk, by_date in days.items() if _absent_in_a_row(by_date) >= settings.absent_days}


def _absent_in_a_row(by_date):
    count = 0
    for day in sorted(by_date, reverse=True):   # the newest day first
        if by_date[day] in NOT_WORK_DAYS:
            continue
        if by_date[day] != ABSENT:
            break
        count += 1
    return count
