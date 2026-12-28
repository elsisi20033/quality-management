"""«الحسابات الغايبة»: its settings and the people who don't open the app now (quality/absent/ finds them)."""
from django.conf import settings
from django.db import models
from django.utils import timezone

from .general import _num


def _skipped_at_first():
    return ["viewer"]   # «الإدارة (عرض فقط)»: no work waits on them


class AbsentSettings(models.Model):
    """When someone counts as absent, and how often their manager hears of it (one row)."""

    enabled = models.BooleanField("متابعة الحسابات الغايبة شغالة", default=True)
    days = _num("بعد كام يوم من غير ما يفتح البرنامج", 3, 1, 60,
                "اللي عمره ما فتح: بتتحسب من يوم ما حسابه اتعمل. واللي ليه بديل إجازة مبيتحسبش غايب.")
    only_with_work = models.BooleanField("التنبيه للي عنده شغل واقف بس", default=True,
                                         help_text="الباقيين بيظهروا في «فريقي» من غير تنبيه.")
    repeat_days = _num("نفكّر تاني كل كام يوم لو لسه غايب", 7, 0, 90, "0 = تنبيه مرة واحدة بس.")
    check_hours = _num("نراجع الحسابات كل (ساعة)", 3, 1, 168)
    skip_jobs = models.JSONField("وظايف مش بنتابعها", default=_skipped_at_first, blank=True)
    # when the accounts were last checked (set by the app: absent/watch.py)
    last_check = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        verbose_name = "إعدادات الحسابات الغايبة"
        verbose_name_plural = "إعدادات الحسابات الغايبة"

    def __str__(self):
        return "الحسابات الغايبة"

    @classmethod
    def get(cls):
        return cls.objects.order_by("pk").first() or cls.objects.create()


class AbsentPerson(models.Model):
    """Someone who doesn't open the app now, and the work stopped at them. The row goes away when they are back."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="absent_row",
                                verbose_name="المستخدم")
    since = models.DateTimeField("آخر مرة فتح البرنامج", null=True, blank=True)   # None: never opened it
    # work nobody else can do: everyone responsible for it is absent too
    reports = models.PositiveIntegerField("تقارير", default=0)
    claims = models.PositiveIntegerField("بلاغات", default=0)
    items = models.PositiveIntegerField("بنود إدارته", default=0)
    late = models.PositiveIntegerField("متأخر منهم", default=0)
    checked_at = models.DateTimeField(default=timezone.now)
    told_at = models.DateTimeField("آخر تنبيه", null=True, blank=True)

    class Meta:
        verbose_name = "حساب غايب"
        verbose_name_plural = "الحسابات الغايبة"

    def __str__(self):
        return str(self.user)

    @property
    def work(self):
        return self.reports + self.claims + self.items
