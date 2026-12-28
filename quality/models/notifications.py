"""Notifications in the app, phone (push) subscriptions, reminders already sent and offline saves already received."""
from django.conf import settings
from django.db import models
from django.utils import timezone

from .evaluations import Evaluation


class NotificationQuerySet(models.QuerySet):
    """create() and bulk_create() also send the new notifications to the users' phones (push.py)."""

    def bulk_create(self, objs, *args, **kwargs):
        from ..push_kinds import guess
        objs = list(objs)
        for n in objs:   # its kind, for the phone settings (see push_kinds.py)
            n.kind = n.kind or guess(n.url, n.text)
        made = super().bulk_create(objs, *args, **kwargs)
        from ..push import schedule
        schedule([n.pk for n in made])
        return made

    def create(self, **kwargs):
        from ..push_kinds import guess
        kwargs["kind"] = kwargs.get("kind") or guess(kwargs.get("url"), kwargs.get("text"))
        n = super().create(**kwargs)
        from ..push import schedule
        schedule([n.pk])
        return n


class Notification(models.Model):
    """An in-app alert shown under the bell icon (and pushed to the phone, see push.py)."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    text = models.CharField(max_length=300)
    url = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    read = models.BooleanField(default=False, db_index=True)
    # what it is about (push_kinds.KINDS): each person picks the kinds that reach the phone
    kind = models.CharField(max_length=20, blank=True, default="")

    class Meta:
        verbose_name = "تنبيه"
        verbose_name_plural = "التنبيهات"
        ordering = ["-created_at", "-id"]

    objects = NotificationQuerySet.as_manager()


class PushKey(models.Model):
    """The app's own signing key for phone notifications (VAPID), made on first use."""

    private_pem = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)


class PushSubscription(models.Model):
    """One phone (browser) that turned notifications on, for one user."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="push_subscriptions")
    endpoint = models.TextField(unique=True)
    p256dh = models.CharField(max_length=200)
    auth = models.CharField(max_length=100)
    agent = models.CharField(max_length=200, blank=True)
    # the app's address it was turned on from: the browser writes it on every message. Empty = from before it was kept
    site = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    last_ok = models.DateTimeField(null=True, blank=True)
    fails = models.PositiveSmallIntegerField(default=0)

    class Meta:
        verbose_name = "موبايل عليه إشعارات"
        verbose_name_plural = "الموبايلات اللي عليها إشعارات"


class ReminderSent(models.Model):
    """One row per reminder round already sent (e.g. «maintenance:2026-11-28»), so it goes out once."""

    key = models.CharField(max_length=60, unique=True)
    sent_at = models.DateTimeField(default=timezone.now)


class SubmissionReceipt(models.Model):
    """One saved submission of the entry form, by the id the browser gave it.
    A draft uploaded again after a lost connection is recognised and not applied twice (no duplicate photos)."""

    client_id = models.CharField(max_length=64, unique=True)
    evaluation = models.ForeignKey(Evaluation, on_delete=models.CASCADE, related_name="receipts")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    offline = models.BooleanField(default=False)   # uploaded later from the phone's waiting list
    created_at = models.DateTimeField(auto_now_add=True)


class AlertSetting(models.Model):
    """How one alert of the app is sent, as changed in its settings (quality/alerts/): one row per changed alert.
    An alert with no row is sent as written in its part's list (on, its default people and text)."""

    key = models.CharField(max_length=60, unique=True)        # «part.code», e.g. «complaints.new»
    on = models.BooleanField("التنبيه شغال", default=True)
    to = models.JSONField("مين يوصله", null=True, blank=True)    # codes; null = the default
    text = models.CharField("نص التنبيه", max_length=300, blank=True)   # empty = the default text
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "إعداد تنبيه"
        verbose_name_plural = "إعدادات التنبيهات"

    def __str__(self):
        return self.key
