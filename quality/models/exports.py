"""PDF and Excel reports made in the background: each request is one row, made by the person who asked, done by
quality/exports/ and kept a few days (a setting of «الإعدادات العامة»)."""
from django.conf import settings
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils import timezone

from .evaluations import erase_file

EXPORT_FORMATS = [("pdf", "PDF"), ("xlsx", "إكسيل")]
EXPORT_STATUSES = [
    ("waiting", "مستني دوره"),
    ("working", "بيتجهز"),
    ("done", "جاهز"),
    ("failed", "محصلش"),
]


def export_path(instance, filename):
    return f"exports/{filename}"


class ReportExport(models.Model):
    """One PDF / Excel report someone asked for: its filters, where it is (waiting, working, done, failed) and the
    file once it's ready."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="report_exports")
    # what makes the file: a name in exports.registry (e.g. «list» = the PDF / Excel of the reports list)
    source = models.CharField(max_length=30, default="list")
    fmt = models.CharField("النوع", max_length=5, choices=EXPORT_FORMATS)
    params = models.JSONField(default=dict, blank=True)     # what the source needs, e.g. report, branch, from, to
    base_url = models.CharField(max_length=300, blank=True)  # the app's address, for links inside the PDF
    # what the person could see when they asked ({"branches", "caps"}): the file isn't opened after losing some of it
    scope = models.JSONField(default=dict, blank=True)
    title = models.CharField("التقرير", max_length=200, blank=True)
    status = models.CharField("الحالة", max_length=10, choices=EXPORT_STATUSES, default="waiting", db_index=True)
    file = models.FileField(upload_to=export_path, blank=True)
    filename = models.CharField(max_length=200, blank=True)  # the name the person's phone saves it under
    error = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "تقرير PDF / إكسيل مطلوب"
        verbose_name_plural = "تقارير PDF والإكسيل المطلوبة"
        ordering = ["-created_at", "-id"]

    @property
    def finished(self):
        return self.status in ("done", "failed")


@receiver(post_delete, sender=ReportExport)
def _delete_export_file(sender, instance, **kwargs):
    if instance.file:
        erase_file(instance.file)
