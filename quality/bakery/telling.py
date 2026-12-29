"""Who the alerts go to, and telling the bakery or the store what is needed when an order closes."""
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from .. import alerts
from ..models import Notification
from ..permissions import can, descendants, own_ids, role_of
from .common import fills, settings
from .times import day_words, time_words


def _orders_for(user, branch):
    """Does this person order the bread of the branch they work in (its manager, its assistant)? Whoever has jobs under
    theirs in the chart (an operations manager) may order too, but isn't one of the branch's people."""
    return (can(user, "bread_order.edit") and not descendants(role_of(user))
            and (branch is None or branch.pk in own_ids(user)))


def people(codes, branch=None):
    """The people behind the «who» codes, each once; of one branch when it is given. A system admin has every permission,
    so they are told only when their job is chosen by name."""
    found = alerts.job_people(codes, branch)
    if {"bakery", "store", "branch"} & set(codes):
        users = get_user_model().objects.filter(is_active=True).select_related("profile").prefetch_related("profile__branches")
        for user in users:
            if role_of(user) != "admin" and ("bakery" in codes and fills(user, to_store=False)
                                             or "store" in codes and fills(user, to_store=True)
                                             or "branch" in codes and _orders_for(user, branch)):
                found.append(user)
    return list({u.pk: u for u in found}.values())


def quantities(totals):
    """«400 رغيف شامي، 200 رغيف حبة كاملة»."""
    return "، ".join(f"\u2068{t['quantity']}\u2069 {t['unit']} {t['name']}" for t in totals if t["quantity"])


def _opens(user, slot):
    """What the alert opens: the order's PDF, or its place in the page (also for somebody told who doesn't make it ready)."""
    if settings().alert_pdf and fills(user, slot.to_store):
        return reverse("bakery_pdf", args=[slot.batch.pk])
    return f"{reverse('bakery_make')}?day={slot.day}#{slot.key}"


def tell_make(slot, totals):
    """Tell the bakery, or the store when the order goes there."""
    code = "bakery.store" if slot.to_store else "bakery.make"
    text = alerts.text(code, الأوردر=slot.label, اليوم=day_words(slot.day, timezone.localdate()),
                       الكميات=quantities(totals), الديدلاين=time_words(slot.deadline_at))
    if text:
        Notification.objects.bulk_create([Notification(user=u, text=text[:300], url=_opens(u, slot), kind="bakery")
                                          for u in people(alerts.who(code))])
