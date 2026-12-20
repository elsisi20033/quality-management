"""Shifts and where the phone was during a shift."""
from django.conf import settings
from django.db import models
from django.utils import timezone

from .branches import Branch


class Shift(models.Model):
    """A supervisor's work shift: started and ended from the phone, with where they were at each end.
    While a shift is open, the open app sends the phone's location every few minutes (LocationPing)."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="shifts")
    started_at = models.DateTimeField(default=timezone.now, db_index=True)
    ended_at = models.DateTimeField(null=True, blank=True, db_index=True)
    ended_auto = models.BooleanField(default=False)   # closed by the system after too long, not by the user

    class Meta:
        verbose_name = "شيفت"
        verbose_name_plural = "الشيفتات"
        ordering = ["-started_at"]
        constraints = [models.UniqueConstraint(fields=["user"], condition=models.Q(ended_at__isnull=True),
                                               name="one_open_shift_per_user")]

    def __str__(self):
        return f"{self.user} — {self.started_at:%Y-%m-%d %H:%M}"


class LocationPing(models.Model):
    """One location of a user's phone: at the start/end of a shift, every few minutes while the app is open
    during a shift, and when a report is saved. Kept for settings.LOCATION_KEEP_DAYS days."""

    SOURCES = [("start", "بداية الشيفت"), ("end", "نهاية الشيفت"), ("beat", "أثناء الشيفت"),
               ("evaluation", "حفظ تقييم")]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="pings")
    shift = models.ForeignKey(Shift, null=True, blank=True, on_delete=models.CASCADE, related_name="pings")
    at = models.DateTimeField(default=timezone.now, db_index=True)
    lat = models.FloatField()
    lng = models.FloatField()
    accuracy = models.FloatField(null=True, blank=True)
    source = models.CharField(max_length=12, choices=SOURCES, default="beat")
    branch = models.ForeignKey(Branch, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    distance_m = models.PositiveIntegerField(null=True, blank=True)   # from `branch` (the nearest one)
    inside = models.BooleanField(default=False)   # within that branch's radius

    class Meta:
        verbose_name = "موقع"
        verbose_name_plural = "المواقع"
        ordering = ["at", "id"]
        indexes = [models.Index(fields=["user", "at"])]
