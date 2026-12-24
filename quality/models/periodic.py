"""The weekly and monthly reports for management: their settings and the PDFs made."""
import datetime

from django.conf import settings
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils import timezone

from .branches import Branch
from .evaluations import erase_file


class DigestSettings(models.Model):
    """The weekly report for management (one row): which reports it covers, who gets it and when it's made."""

    enabled = models.BooleanField("التقرير الأسبوعي شغال", default=False)
    weekday = models.PositiveSmallIntegerField("يتعمل يوم", default=5)        # Saturday, for the week that ended
    send_time = models.TimeField("الساعة", default=datetime.time(9, 0))
    kinds = models.JSONField(default=list, blank=True)        # report keys; empty = every report seen by branch
    roles = models.JSONField(default=list, blank=True)        # job codes that get it
    include_plan = models.BooleanField("خطة الزيارات (المخطط والمتعمل)", default=True)
    include_due = models.BooleanField("التقارير اللي متعملتش في معادها", default=True)
    include_approval = models.BooleanField("الاعتماد والإجراءات التصحيحية المفتوحة", default=True)
    include_departments = models.BooleanField("الإدارات: تقارير كل إدارة قدام أهدافها وشكاويها", default=True)
    include_capa = models.BooleanField("ترتيب الفروع في الرد على الإجراءات التصحيحية وفعاليتها", default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "إعدادات التقرير الأسبوعي"
        verbose_name_plural = "إعدادات التقرير الأسبوعي"

    @classmethod
    def get(cls):
        return cls.objects.order_by("pk").first() or cls.objects.create(enabled=True, roles=["admin", "quality_manager"])


def digest_path(instance, filename):
    return f"digests/{filename}"


class WeeklyDigest(models.Model):
    """A weekly report made (the PDF is kept, so the archive stays as it was sent)."""

    week_start = models.DateField("الأسبوع", unique=True)
    pdf = models.FileField(upload_to=digest_path)
    created_at = models.DateTimeField(default=timezone.now)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")   # empty = made on its own on schedule
    summary = models.JSONField(default=dict, blank=True)

    class Meta:
        verbose_name = "تقرير أسبوعي"
        verbose_name_plural = "التقارير الأسبوعية"
        ordering = ["-week_start"]


@receiver(post_delete, sender=WeeklyDigest)
def _delete_digest_file(sender, instance, **kwargs):
    if instance.pdf:
        erase_file(instance.pdf)


def _monthly_roles():
    return ["admin", "quality_manager"]


def _monthly_branch_roles():
    return ["branch_manager"]


class MonthlySettings(models.Model):
    """The monthly report of each branch (one row): when it's made and who gets it. Each branch gets its own PDF,
    made on its own for the month that ended."""

    enabled = models.BooleanField("التقرير الشهري شغال", default=True)
    day = models.PositiveSmallIntegerField("يتعمل يوم", default=1)         # day of the month, 1..28
    send_time = models.TimeField("الساعة", default=datetime.time(9, 0))
    roles = models.JSONField(default=_monthly_roles, blank=True)            # jobs that get every branch's report
    branch_roles = models.JSONField(default=_monthly_branch_roles, blank=True)   # jobs that get their branches' own
    # «ملخص الشهر» written by Claude through the MCP connection (monthly_summary.py)
    SUMMARY_MODES = [("off", "مقفول"), ("review", "أراجعه وأوافق عليه الأول"), ("auto", "يدخل التقرير على طول")]
    summary_mode = models.CharField("ملخص الشهر من كلود", max_length=10, choices=SUMMARY_MODES, default="review")
    summary_hint = models.TextField(
        "المطلوب في الملخص", blank=True,
        default="فقرة قصيرة بالعامية المصرية لكل فرع: إيه اللي اتحسن الشهر ده، وإيه المشاكل اللي بتتكرر وفين، "
                "والإجراءات التصحيحية اتردّ عليها ولا لأ، والشكاوى. من غير أرقام كتير ومن غير مقدمات.")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "إعدادات التقرير الشهري"
        verbose_name_plural = "إعدادات التقرير الشهري"

    @classmethod
    def get(cls):
        return cls.objects.order_by("pk").first() or cls.objects.create()


def monthly_path(instance, filename):
    return f"monthly/{filename}"


class MonthlyReport(models.Model):
    """One branch's monthly report (the PDF is kept, so the archive stays as it was sent)."""

    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name="monthly_reports")
    month = models.DateField("الشهر")   # its first day
    pdf = models.FileField(upload_to=monthly_path)
    created_at = models.DateTimeField(default=timezone.now)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")   # empty = made on its own on schedule
    summary = models.JSONField(default=dict, blank=True)

    class Meta:
        verbose_name = "تقرير شهري لفرع"
        verbose_name_plural = "التقارير الشهرية للفروع"
        ordering = ["-month", "branch__order", "branch__name"]
        constraints = [models.UniqueConstraint(fields=["branch", "month"], name="monthly_report_once")]


@receiver(post_delete, sender=MonthlyReport)
def _delete_monthly_file(sender, instance, **kwargs):
    if instance.pdf:
        erase_file(instance.pdf)


class MonthlySummary(models.Model):
    """«ملخص الشهر» of one branch: a paragraph Claude writes through the MCP connection. Shown at the top of the
    branch's monthly report once approved (on its own when «summary_mode» is «auto»)."""

    STATUSES = [("draft", "مستني المراجعة"), ("approved", "اتوافق عليه")]

    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name="monthly_summaries")
    month = models.DateField("الشهر")   # its first day
    text = models.TextField("الملخص")
    status = models.CharField(max_length=10, choices=STATUSES, default="draft")
    written_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")   # whose Claude wrote it
    written_at = models.DateTimeField(default=timezone.now)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")   # empty when it went in on its own («auto»)
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "ملخص شهري لفرع"
        verbose_name_plural = "ملخصات الشهر"
        ordering = ["-month", "branch__order", "branch__name"]
        constraints = [models.UniqueConstraint(fields=["branch", "month"], name="monthly_summary_once")]
