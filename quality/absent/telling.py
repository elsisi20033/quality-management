"""Telling the managers about the absent people: one alert about one person, or a single one for all of them."""
import datetime

from django.urls import reverse

from .. import alerts
from ..models import AbsentPerson, Notification
from ..permissions import can, descendants, managers_of, role_name, role_of

MOST_NAMES = 4   # names written in one alert; the rest are counted


def _ltr(value):
    """A number kept in one piece inside Arabic text."""
    return f"\u2066{value}\u2069"


def name_of(user):
    return user.get_full_name() or user.username


def away_text(row, now):
    """«مفتحش البرنامج من 4 أيام», or that they never opened it."""
    if row.since is None:
        return "لسه مفتحش البرنامج خالص"
    days = max((now - row.since).days, 1)
    word = "أيام" if 3 <= days <= 10 else "يوم"
    return f"مفتحش البرنامج من {_ltr(days)} {word}"


def work_text(rows):
    """«بلاغات 8، تقارير 2 (متأخر 6)» for these people together."""
    counts = [(label, sum(getattr(r, field) for r in rows))
              for field, label in (("claims", "بلاغات"), ("reports", "تقارير"), ("items", "بنود"))]
    shown = "، ".join(f"{label} {_ltr(n)}" for label, n in counts if n)
    late = sum(r.late for r in rows)
    return (shown + (f" (متأخر {_ltr(late)})" if late else "")) or "مفيش"


def _due(rows, s, now):
    """Those to tell about now: with stopped work (unless the settings want everyone), not told yet or told long ago."""
    again = now - datetime.timedelta(days=s.repeat_days)
    return [r for r in rows if (r.work or not s.only_with_work)
            and (r.told_at is None or (s.repeat_days and r.told_at <= again))]


def _people(row, codes, shared):
    """Who hears about this person (never themselves). `shared`: the people the same for everyone."""
    found = shared + (managers_of(row.user) if "manager" in codes else [])
    return [u for u in {u.pk: u for u in found}.values() if u.pk != row.user_id]


def _link(user):
    """The list in «فريقي», for whoever may open it."""
    return reverse("team") + "#absent" if can(user, "team.view") and descendants(role_of(user)) else ""


def _text(rows, now):
    if len(rows) == 1:
        row = rows[0]
        return alerts.text("absent.one", الاسم=name_of(row.user), الوظيفة=role_name(role_of(row.user)),
                           المدة=away_text(row, now), الشغل=work_text(rows))
    names = "، ".join(name_of(r.user) for r in rows[:MOST_NAMES])
    if len(rows) > MOST_NAMES:
        names += f" و{_ltr(len(rows) - MOST_NAMES)} غيرهم"
    return alerts.text("absent.many", العدد=_ltr(len(rows)), الأسماء=names, الشغل=work_text(rows))


def tell(rows, s, now):
    """Tell about the people of `rows` whose time it is, and remember when."""
    from ..security import _admins
    codes = alerts.who("absent.one")
    shared = (_admins() if "admins" in codes else []) + alerts.job_people(codes)
    mine = {}   # person told → the absent people they hear about, the most stopped work first
    for row in sorted(_due(rows, s, now), key=lambda r: -r.work):
        for user in _people(row, codes, shared):
            mine.setdefault(user, []).append(row)
    notes, told = [], set()
    for user, about in mine.items():
        text = _text(about, now)
        if text:
            notes.append(Notification(user=user, text=text[:300], url=_link(user), kind="absent"))
            told.update(r.pk for r in about)
    Notification.objects.bulk_create(notes)
    AbsentPerson.objects.filter(pk__in=told).update(told_at=now)
