"""A report's approval settings (ApprovalPolicy) and counting hours to a deadline: working days only, or every hour."""
import datetime

from django.utils import timezone

from ..page_memo import once

def weekend():
    """The days off (datetime.weekday(): 4 = Friday, 5 = Saturday), from «الإعدادات العامة». A whole week off
    can't be counted, so it means no day off."""
    from ..general import current
    days = {int(d) for d in current().weekend or ()}
    return days if len(days) < 7 else set()


def policy(kind="quality"):
    """The approval settings of one report (quality visit, maintenance report, branch visit)."""
    from ..models import ApprovalPolicy
    return once(("policy", kind), lambda: ApprovalPolicy.get(kind))


def active(kind):
    """Whether reports of this kind go through approval."""
    return policy(kind).enabled


# ---------- working hours ----------

def _next_midnight(dt):
    return datetime.datetime.combine(dt.date() + datetime.timedelta(days=1), datetime.time(0), tzinfo=dt.tzinfo)


def add_hours(start, hours, pol=None):
    """`start` + `hours`, skipping the days off when the policy counts working days only."""
    pol = pol or policy()
    if not pol.working_days:
        return start + datetime.timedelta(hours=hours)
    off = weekend()
    cur = timezone.localtime(start)
    left = datetime.timedelta(hours=hours)
    while True:
        end = _next_midnight(cur)
        if cur.weekday() in off:
            cur = end
            continue
        if left <= end - cur:
            return cur + left
        left -= end - cur
        cur = end


def hours_between(start, end, pol=None):
    """Hours from `start` to `end` that count (0 if end is before start)."""
    pol = pol or policy()
    if end <= start:
        return 0.0
    if not pol.working_days:
        return (end - start).total_seconds() / 3600
    off = weekend()
    cur, end = timezone.localtime(start), timezone.localtime(end)
    total = datetime.timedelta()
    while cur < end:
        stop = min(_next_midnight(cur), end)
        if cur.weekday() not in off:
            total += stop - cur
        cur = stop
    return total.total_seconds() / 3600


def time_left_label(deadline, now=None):
    if not deadline:
        return ""
    h = hours_between(now or timezone.now(), deadline)
    if h <= 0:
        return "المدة خلصت"
    if h < 1:
        return f"فاضل {max(1, round(h * 60))} دقيقة"
    return f"فاضل {int(h)} ساعة"
