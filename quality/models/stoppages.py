"""«توقف العمل»: each time a branch or the call centre stopped working (from … to …) and why, the reasons to choose from,
and the settings. The pages are in quality/stoppages/."""
from django.conf import settings
from django.db import models
from django.db.models import BigIntegerField, Q
from django.db.models.functions import Coalesce
from django.utils import timezone

from ..page_memo import once
from .branches import Branch
from .general import _num


class StoppageReason(models.Model):
    """Why the work stopped («قطع كهرباء», «عطل في السيستم» …), chosen from a list so the times can be added up."""

    name = models.CharField("السبب", max_length=100, unique=True)
    needs_note = models.BooleanField("لازم تفاصيل", default=False)
    active = models.BooleanField("نشط", default=True)
    order = models.PositiveIntegerField("الترتيب", default=0)

    class Meta:
        verbose_name = "سبب توقف"
        verbose_name_plural = "أسباب التوقف"
        ordering = ["order", "name"]

    def __str__(self):
        return self.name


class Stoppage(models.Model):
    """One time a place stopped working: open until somebody says it works again. It keeps the reason's name, so renaming
    or deleting the reason later doesn't change it."""

    # empty = the call centre. A deleted branch takes its stoppages with it (and brings them back), so they never turn
    # into the call centre's
    branch = models.ForeignKey(Branch, null=True, blank=True, on_delete=models.CASCADE, related_name="stoppages",
                               verbose_name="الفرع")
    reason = models.ForeignKey(StoppageReason, null=True, blank=True, on_delete=models.SET_NULL, related_name="stoppages",
                               verbose_name="السبب")
    reason_name = models.CharField("السبب", max_length=100, blank=True)
    note = models.TextField("التفاصيل", max_length=1000, blank=True)
    started_at = models.DateTimeField("وقف من", db_index=True)
    ended_at = models.DateTimeField("رجع يشتغل", null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+", verbose_name="اللي سجّل")
    ended_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name="+", verbose_name="اللي قال إنه رجع")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "توقف عن العمل"
        verbose_name_plural = "التوقفات عن العمل"
        ordering = ["-started_at", "-id"]
        # one open stoppage per place; 0 stands for the call centre, because two empty values aren't «the same» to a database
        constraints = [models.UniqueConstraint(Coalesce("branch", 0, output_field=BigIntegerField()),
                                               condition=Q(ended_at=None), name="one_open_stoppage")]

    def __str__(self):
        return f"{self.place} ({timezone.localtime(self.started_at):%Y-%m-%d})"

    @property
    def place(self):
        """The branch's name, or the call centre's."""
        return self.branch.name if self.branch_id else StoppageSettings.current().centre_name

    @property
    def bar_text(self):
        """What the bar on top of the pages says under the place's name."""
        return self.reason_name or "السبب لسه مش معروف"

    def seconds(self, now=None):
        """How long it was stopped (until now while it still is)."""
        return max(0, int(((self.ended_at or now or timezone.now()) - self.started_at).total_seconds()))


class StoppageSettings(models.Model):
    """How the page works (one row)."""

    enabled = models.BooleanField("تسجيل التوقف شغال", default=True)
    centre_name = models.CharField("اسم الكول سنتر", max_length=60, default="الكول سنتر",
                                   help_text="بيظهر كده في الصفحة والتنبيهات.")
    need_reason = models.BooleanField("السبب لازم يتكتب قبل قفل التوقف", default=True,
                                      help_text="وقت ما المكان يقف ينفع السبب يتساب فاضي لحد ما يتعرف.")
    bar_on = models.BooleanField("شريط فوق كل الصفحات", default=True,
                                 help_text="بيقول مين واقف دلوقتي وليه، لكل اللي معاه صلاحية «شريط توقف العمل».")
    bar_title = models.CharField("عنوان الشريط", max_length=60, default="واقف عن العمل دلوقتي")
    can_hide = models.BooleanField("كل واحد يقدر يخفي الشريط عنده", default=True,
                                   help_text="بيفضل منه سطر صغير، وبيرجع لوحده لو مكان جديد وقف.")
    refresh_seconds = _num("الشريط يتحدّث كل (ثانية)", 15, 5, 300)
    back_days = _num("أقدم توقف ينفع يتسجل (يوم)", 7, 1, 365, "علشان تقدر تسجل توقف حصل قبل كده.")
    page_days = _num("السجل يفتح على آخر (يوم)", 30, 1, 365)

    class Meta:
        verbose_name = "إعدادات توقف العمل"
        verbose_name_plural = "إعدادات توقف العمل"

    def __str__(self):
        return "توقف العمل"

    @classmethod
    def get(cls):
        return cls.objects.order_by("pk").first() or cls.objects.create()

    @classmethod
    def current(cls):
        """The settings, read once while a page is made."""
        return once("stoppage settings", cls.get)
