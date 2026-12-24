"""«الأخطاء»: what broke in the app. The same fault happening again is counted on its own row, not a new one."""
from django.db import models
from django.utils import timezone


class AppError(models.Model):
    """One fault: what it is, where it happened last, how many times, and whether it was marked as fixed.
    Written by quality/errors/recorder.py. No form contents are kept, only the page and the person."""

    key = models.CharField(max_length=40, unique=True)          # the kind of fault and where in the code (a hash)
    title = models.CharField("الخطأ", max_length=300)           # e.g. «ValueError: …»
    place = models.CharField("مكانه في الكود", max_length=200, blank=True)
    trace = models.TextField("التفاصيل", blank=True)
    path = models.CharField("آخر صفحة", max_length=300, blank=True)   # blank = background work
    method = models.CharField(max_length=10, blank=True)
    user_label = models.CharField("آخر مستخدم", max_length=150, blank=True)
    times = models.PositiveIntegerField("عدد المرات", default=1)
    first_at = models.DateTimeField(default=timezone.now)
    last_at = models.DateTimeField(default=timezone.now, db_index=True)
    fixed_at = models.DateTimeField(null=True, blank=True)      # «اتصلّح»; cleared when it happens again

    class Meta:
        verbose_name = "خطأ في البرنامج"
        verbose_name_plural = "الأخطاء"
        ordering = ["-last_at", "-id"]
