"""«الإنذار المبكر»: its settings and the warnings given (quality/early/ finds them and tells the people)."""
import datetime

from django.db import models
from django.db.models import Q
from django.utils import timezone

from .branches import Branch
from .general import _num


def _early_kinds():
    return ["quality"]


class EarlySettings(models.Model):
    """When a branch gets an early warning (one row): its rating dropped, or its complaints rose."""

    enabled = models.BooleanField("الإنذار المبكر شغال", default=True)
    # the rating: the average of the last visits against the average of the visits before them
    score_on = models.BooleanField("إنذار لما التقييم ينزل", default=True)
    drop_points = _num("ينزل كام نقطة", 10, 1, 100, "مثلاً من 90% لـ 80% = 10 نقط.")
    recent_visits = _num("متوسط آخر كام زيارة", 2, 1, 10, "زيارة واحدة = إنذار أسرع، بس ممكن يكون يوم وحش وخلاص.")
    base_visits = _num("نقارنه بكام زيارة قبلهم", 4, 1, 30)
    look_back_days = _num("الزيارات من آخر (يوم)", 90, 7, 365, "الزيارات الأقدم من كده مش بتتحسب.")
    kinds = models.JSONField("التقارير اللي بنتابعها", default=_early_kinds, blank=True)
    # the complaints: the last days against the usual number in as many days
    complaints_on = models.BooleanField("إنذار لما الشكاوى تزيد", default=True)
    complaint_days = _num("شكاوى آخر (يوم)", 7, 1, 60)
    complaint_rise = _num("تزيد عن المعتاد بنسبة (%)", 50, 1, 1000, "50 = لو المعتاد 4 شكاوى، الإنذار من 6.")
    complaint_min = _num("أقل عدد شكاوى للإنذار", 3, 1, 100, "علشان شكوى أو اتنين ميعملوش إنذار.")
    complaint_periods = _num("المعتاد = متوسط كام فترة قبلها", 4, 1, 26, "4 فترات × 7 أيام = الشهر اللي قبلها.")
    # how it works
    check_hours = _num("نراجع الفروع كل (ساعة)", 3, 1, 168)
    quiet_days = _num("مانبعتش نفس الإنذار تاني قبل (يوم)", 7, 0, 90, "لو الفرع اتحسن ورجع نزل في المدة دي.")
    group_over = _num("نجمّعهم في تنبيه واحد لو أكتر من", 3, 1, 50, "إنذارات جديدة للشخص في نفس المرة.")
    ended_days = _num("الإنذار اللي خلص يفضل ظاهر (يوم)", 30, 0, 365)
    # when the branches were last checked (set by the app: early/watch.py)
    last_check = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        verbose_name = "إعدادات الإنذار المبكر"
        verbose_name_plural = "إعدادات الإنذار المبكر"

    def __str__(self):
        return "الإنذار المبكر"

    @classmethod
    def get(cls):
        return cls.objects.order_by("pk").first() or cls.objects.create()


class EarlyWarning(models.Model):
    """One warning about a branch: open while the problem is there, ended (with its date) once it is gone."""

    KINDS = [("score", "التقييم نزل"), ("complaints", "الشكاوى زادت")]

    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name="early_warnings", verbose_name="الفرع")
    kind = models.CharField("النوع", max_length=12, choices=KINDS)
    report = models.CharField("التقرير", max_length=30, blank=True)   # the report's key («score» only)
    before = models.DecimalField("كان", max_digits=7, decimal_places=1)   # % or the usual number of complaints
    now = models.DecimalField("بقى", max_digits=7, decimal_places=1)
    span = models.PositiveIntegerField("عن كام زيارة / يوم")   # how many visits or days «now» is about
    started_at = models.DateTimeField("بدأ", default=timezone.now)
    ended_at = models.DateTimeField("خلص", null=True, blank=True)

    class Meta:
        verbose_name = "إنذار مبكر"
        verbose_name_plural = "الإنذارات المبكرة"
        ordering = ["-started_at", "-id"]
        constraints = [models.UniqueConstraint(fields=["branch", "kind", "report"], condition=Q(ended_at=None),
                                               name="one_open_early_warning")]

    def __str__(self):
        return f"{self.get_kind_display()} — {self.branch}"

    @property
    def complaints_from(self):
        """The first day of the days «now» counts complaints in, as of today."""
        return timezone.localdate() - datetime.timedelta(days=self.span - 1)
