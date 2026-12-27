"""Who hears that a product ran out or is available again, and sending it."""
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from .. import alerts
from ..models import Notification
from ..permissions import branch_allowed, can, role_of
from .common import duration

# the permission behind each «who» code of alert_list.WHO
NEEDS = {"bar": "stockout_bar.view", "branch": "stockout.edit"}


def people(branch, codes):
    """The people behind the «who» codes who see `branch`, each once. A system admin has every permission, so they are
    told only when their job is chosen by name."""
    caps = [NEEDS[code] for code in codes if code in NEEDS]
    found = alerts.job_people(codes)
    if caps:
        users = get_user_model().objects.filter(is_active=True).select_related("profile")
        found += [u for u in users if role_of(u) != "admin" and any(can(u, cap) for cap in caps)]
    return [u for u in {u.pk: u for u in found}.values() if branch_allowed(u, branch)]


def _send(key, branch, by, **values):
    text = alerts.text(key, الفرع=branch.name, **values)
    if text:
        Notification.objects.bulk_create([
            Notification(user=u, text=text[:300], url=reverse("stockouts"), kind="stockouts")
            for u in people(branch, alerts.who(key)) if u != by])


def _hour(moment):
    return f"\u2066{timezone.localtime(moment):%H:%M}\u2069"


def until_words(until):
    return f"لحد الساعة {_hour(until)}" if until else "لحد ما يتوفر"


def tell_out(branch, outs, by):
    """One alert for everything reported together."""
    since = _hour(min(out.started_at for out in outs))
    _send("stockouts.out", branch, by, المنتجات="، ".join(out.product_name for out in outs), الوقت=since,
          لحد=until_words(outs[0].until))


def tell_back(out, by):
    _send("stockouts.back", out.branch, by, المنتج=out.product_name, المدة=duration(out.seconds()))


def tell_ended(out):
    """Its time came: the branch's people hear it too, to report it again if it is still out."""
    _send("stockouts.ended", out.branch, None, المنتج=out.product_name, المدة=duration(out.seconds()))
