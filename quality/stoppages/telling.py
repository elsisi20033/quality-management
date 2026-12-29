"""Who hears that a place stopped or works again, and sending it."""
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from .. import alerts
from ..models import Notification
from ..permissions import branch_allowed, can, role_of
from ..stockouts.common import clock, duration


def _sees(user, stoppage):
    if stoppage.branch_id is None:
        return can(user, "stoppage_centre.view")
    return can(user, "stoppage.view") and branch_allowed(user, stoppage.branch)


def people(stoppage, codes):
    """The people behind the «who» codes of alert_list.py who may see this stoppage, each once. A system admin sees
    everything, so they are told only when their job is chosen by name."""
    found = alerts.job_people(codes)
    if "see" in codes:
        users = get_user_model().objects.filter(is_active=True).select_related("profile")
        found += [user for user in users if role_of(user) != "admin"]
    return [user for user in {user.pk: user for user in found}.values() if _sees(user, stoppage)]


def _send(key, stoppage, by, **values):
    text = alerts.text(key, المكان=stoppage.place, السبب=stoppage.reason_name or "لسه مش معروف", **values)
    if text:
        Notification.objects.bulk_create([
            Notification(user=user, text=text[:300], url=reverse("stoppages"), kind="stoppages")
            for user in people(stoppage, alerts.who(key)) if user != by])


def tell_started(stoppage, by):
    start = timezone.localtime(stoppage.started_at)
    day = "" if start.date() == timezone.localdate() else f"{start:%Y-%m-%d} "
    _send("stoppages.started", stoppage, by, الوقت=f"\u2066{day}{clock(start)}\u2069")


def tell_ended(stoppage, by):
    _send("stoppages.ended", stoppage, by, المدة=duration(stoppage.seconds()))
