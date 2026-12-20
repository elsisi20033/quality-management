"""Complaints next to the quality visits: the branch's complaints of the last «complaint_days» days (in «الإعدادات
العامة», 0 = switched off) show on the new report page and on a visit's page, and the quality items linked to their
problem type («بنود الجودة المرتبطة» in «إعدادات الشكاوى») are marked «💬 فيه شكوى» so the supervisor checks them.
Only for people who may see the branch's complaints."""
import datetime

from django.utils import timezone

from ..general import current as general
from ..models import ComplaintType
from ..permissions import can
from .common import scoped

MOST = 8   # at most this many complaints are listed


def recent(user, branch, day=None):
    """The complaints of `branch` this person may see, of the `complaint_days` days up to `day` (newest first)."""
    days = general().complaint_days
    if branch is None or not days or not can(user, "complaint.view"):
        return []
    day = day or timezone.localdate()
    since = day - datetime.timedelta(days=days - 1)
    return list(scoped(user).filter(branch=branch, date__gte=since, date__lte=day).order_by("-date", "-pk"))


def linked_items(complaints):
    """The ids of the quality items linked to the problem types of these complaints."""
    types = {c.type for c in complaints}
    if not types:
        return set()
    return set(ComplaintType.objects.filter(name__in=types).values_list("items", flat=True)) - {None}


def visit_complaints(user, branch, day=None):
    """What a visit's page and the new report page show: the complaints and the items they are about."""
    found = recent(user, branch, day)
    return {"branch_complaints": found[:MOST], "branch_complaints_more": max(len(found) - MOST, 0),
            "complaint_items": linked_items(found), "complaint_days": general().complaint_days}
