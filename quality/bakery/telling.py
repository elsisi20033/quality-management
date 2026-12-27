"""Telling the bakery how much to make, when an order closes."""
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from .. import alerts
from ..models import Notification
from ..permissions import can, role_of
from .common import settings
from .times import day_words, time_words


def people(codes):
    """The people behind the «who» codes, each once. A system admin has every permission, so they are told only when
    their job is chosen by name."""
    found = alerts.job_people(codes)
    if "bakery" in codes:
        users = get_user_model().objects.filter(is_active=True).select_related("profile")
        found += [u for u in users if role_of(u) != "admin" and can(u, "bread_make.view")]
    return list({u.pk: u for u in found}.values())


def quantities(totals):
    """«400 رغيف شامي، 200 رغيف حبة كاملة»."""
    return "، ".join(f"\u2068{t['quantity']}\u2069 {t['unit']} {t['name']}" for t in totals if t["quantity"])


def _opens(user, slot):
    """What the alert opens: the order's PDF, or its place in the page (also for somebody told who isn't of the bakery)."""
    if settings().alert_pdf and can(user, "bread_make.view"):
        return reverse("bakery_pdf", args=[slot.batch.pk])
    return f"{reverse('bakery_make')}?day={slot.day}#{slot.key}"


def tell_make(slot, totals):
    text = alerts.text("bakery.make", الأوردر=time_words(slot.deliver_at), اليوم=day_words(slot.day, timezone.localdate()),
                       الكميات=quantities(totals), الديدلاين=time_words(slot.deadline_at))
    if text:
        Notification.objects.bulk_create([Notification(user=u, text=text[:300], url=_opens(u, slot), kind="bakery")
                                          for u in people(alerts.who("bakery.make"))])
