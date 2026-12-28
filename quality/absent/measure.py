"""Who is absent now, and the work stopped at each one. Work somebody else can still do isn't stopped: it counts only
when everyone who has to do it is absent."""
import datetime
from dataclasses import dataclass

from django.contrib.auth import get_user_model
from django.db.models import Max
from django.utils import timezone

from ..models import Delegation
from ..page_memo import one_page
from ..permissions import role_of
from .work import open_tasks


@dataclass
class Found:
    """An absent person: when they last opened the app (None = never) and how much work is stopped at them."""
    user: object
    since: datetime.datetime | None
    reports: int = 0
    claims: int = 0
    items: int = 0
    late: int = 0


def _back_from_leave(day):
    """{user id: the last day of their latest leave that has started} (from «بديل الإجازات»)."""
    return dict(Delegation.objects.filter(start__lte=day).order_by().values("absent").annotate(last=Max("end"))
                .values_list("absent", "last"))


def absent_people(s, users, now):
    """Those of `users` who haven't opened the app for `s.days` days. Days of a leave with a substitute don't count."""
    limit = now - datetime.timedelta(days=s.days)
    leaves = _back_from_leave(timezone.localdate(now))
    out = []
    for user in users:
        profile = getattr(user, "profile", None)
        if profile is None or role_of(user) is None or role_of(user) in (s.skip_jobs or []):
            continue
        if (profile.last_opened or user.date_joined) > limit:
            continue
        if user.pk in leaves and leaves[user.pk] >= timezone.localdate(limit):
            continue
        out.append(Found(user, profile.last_opened))
    return out


def find(s, now):
    """Everyone absent now, each with the work stopped at them."""
    with one_page():   # only reads: the same settings and people are asked about for every report
        users = list(get_user_model().objects.filter(is_active=True).select_related("profile")
                     .prefetch_related("profile__branches"))
        found = {f.user.pk: f for f in absent_people(s, users, now)}
        if not found:
            return []
        for task in open_tasks(users, now):
            if not task.people <= found.keys():
                continue   # somebody who opens the app can do it
            for pk in task.people:
                f = found[pk]
                setattr(f, task.kind, getattr(f, task.kind) + 1)
                f.late += task.late
        return list(found.values())
