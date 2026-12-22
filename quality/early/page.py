"""The page «الإنذار المبكر» (the branches with a warning now, and the ones that got better), and its card on the
dashboard. Everyone sees the warnings of their own branches, about the reports they may open."""
import datetime
from urllib.parse import urlencode

from django.db.models import Q
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from ..models import Branch, EarlySettings, EarlyWarning, rtype
from ..permissions import allowed_branches, branch_kinds_seen, can, require

CARD_ROWS = 5   # the dashboard's card stays short: the rest is on the page


def visible(user):
    """The warnings `user` may see (telling.may_see, for a whole list)."""
    if not can(user, "early.view"):
        return EarlyWarning.objects.none()
    about = Q(kind="score", report__in=branch_kinds_seen(user))
    if can(user, "complaint.view"):
        about |= Q(kind="complaints")
    return EarlyWarning.objects.filter(about, branch__in=allowed_branches(user, Branch.objects.filter(active=True))
                                       ).select_related("branch")


def _row(w):
    """A warning for the page: the report's name and the link to the numbers behind it."""
    if w.kind == "score":
        w.report_name = rtype(w.report).name
        query = {"branch": w.branch_id, "p": "90", **({"report": w.report} if w.report != "quality" else {})}
        w.url = reverse("dashboard") + "?" + urlencode(query)
    else:
        w.url = reverse("complaint_dashboard") + "?" + urlencode(
            {"branch": w.branch_id, "p": "custom", "from": w.complaints_from, "to": timezone.localdate()})
    return w


def dashboard_card(user):
    """{"rows", "total"} for the dashboard, or None when there is nothing to show."""
    if not EarlySettings.get().enabled:
        return None
    qs = visible(user).filter(ended_at=None)
    total = qs.count()
    return {"rows": [_row(w) for w in qs[:CARD_ROWS]], "total": total} if total else None


@require("early.view")
def early_warnings(request):
    s = EarlySettings.get()
    since = timezone.now() - datetime.timedelta(days=s.ended_days)
    mine = visible(request.user)
    return render(request, "quality/early/page.html", {
        "s": s, "open": [_row(w) for w in mine.filter(ended_at=None)] if s.enabled else [],
        "ended": [_row(w) for w in mine.filter(ended_at__gt=since).order_by("-ended_at")]})
