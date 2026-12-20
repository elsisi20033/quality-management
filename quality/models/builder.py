"""«صانع التقارير»: a report someone built themselves (which data, columns, filters, grouping), saved under a name
so they can open it again, and shared with jobs if they like. The choices are kept as the page's own address
(`query`), so opening a saved report is just opening the page with them."""
from django.conf import settings
from django.db import models


class SavedReport(models.Model):
    name = models.CharField("اسم التقرير", max_length=120)
    source = models.CharField("البيانات", max_length=30)
    query = models.TextField("الاختيارات", blank=True)   # the page's address after «?» (source, columns, filters …)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.CASCADE,
                              related_name="saved_reports", verbose_name="عمله")
    # who else sees it in their list: the codes of these jobs (and everyone with the builder when `everyone`)
    roles = models.JSONField("الوظايف اللي تشوفه", default=list, blank=True)
    everyone = models.BooleanField("كل اللي عندهم صانع التقارير", default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "تقرير محفوظ"
        verbose_name_plural = "التقارير المحفوظة"
        ordering = ["name"]

    def __str__(self):
        return self.name
