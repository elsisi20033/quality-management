"""A critical item rated 0: who is told at once, and who may see it."""
from django.urls import reverse

from .deadlines import policy
from .people import principals, scope_for
from .telling import alert, name, notify, resolve, route


def critical_people(e, pol=None):
    """Told at once when a critical item gets 0: the branch's operations manager(s), plus the copies set for
    «critical» — whether or not the report is approved yet."""
    pol = pol or policy(e.kind)
    return [u for u in [*resolve(e, ["ops"], pol), *resolve(e, route(pol, "critical"), pol)] if u]


def sees_critical(user, line):
    """`user` was told about this critical item's 0 (or may open the report anyway)."""
    e = line.evaluation
    if scope_for(user, type(e).objects.filter(pk=e.pk)).exists():
        return True
    if not line.critical_sent:
        return False
    told = {u.pk for u in critical_people(e)}
    return any(p.pk in told for p in principals(user))   # or whoever stands in for them today


def critical_alert(e, user):
    """After a save: each critical item rated 0 that wasn't told yet → the operations manager hears now, with what
    the inspector wrote (they may not see a report before its approval: the alert's page shows them that item)."""
    lines = list(e.lines.filter(critical=True, rating=0, critical_sent=False))
    if not lines:
        return
    e.lines.filter(pk__in=[l.pk for l in lines]).update(critical_sent=True)
    people = critical_people(e)
    for l in lines:
        what_ = f" — القراءة {l.value_label} (المسموح {l.range_label})" if l.value is not None else ""
        note = f" — «{l.note[:80]}»" if l.note else ""
        notify(people, alert("critical", البند=l.item_name, الزيارة=name(e), القراءة=what_, الملاحظة=note),
               reverse("critical_line", args=[l.pk]), skip=user)
