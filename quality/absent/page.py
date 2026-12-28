"""The absent people a manager sees at the top of «فريقي» (the page itself is accounts/org.py `team`)."""
from django.db.models import F, Q

from ..models import AbsentPerson, AbsentSettings
from ..permissions import descendants, role_name, role_of


def visible(user):
    """The absent people in the jobs under this person's (all of them for a system admin), the most stopped work
    first. Whoever opened the app since the last check is left out."""
    if not AbsentSettings.get().enabled:
        return []
    rows = (AbsentPerson.objects.filter(user__is_active=True).exclude(user=user)
            .filter(Q(user__profile__last_opened=None) | Q(user__profile__last_opened__lte=F("checked_at")))
            .select_related("user__profile"))
    if role_of(user) != "admin":
        rows = rows.filter(user__profile__role__in=descendants(role_of(user)))
    rows = sorted(rows, key=lambda r: (-r.work, r.user.first_name))
    for row in rows:
        row.job = role_name(role_of(row.user))
    return rows
