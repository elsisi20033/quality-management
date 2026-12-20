"""The weekly visit plan and the targets per branch and section."""
from django.conf import settings
from django.db import models
from django.utils import timezone

from .branches import Branch
from .reports import report_label


class PlannedVisit(models.Model):
    """A visit in the week's plan: a manager gives one of the people under them a branch to visit (fill in a report
    for) on a day. It's done when that person saves that report for that branch that day (or later that week)."""

    date = models.DateField("اليوم", db_index=True)
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name="+", verbose_name="الفرع")
    assignee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="planned_visits",
                                 verbose_name="المشرف")
    kind = models.CharField("التقرير", max_length=20, default="quality")
    note = models.CharField("ملاحظة", max_length=200, blank=True)
    planned_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    created_at = models.DateTimeField(default=timezone.now)
    missed_sent = models.BooleanField(default=False)   # «didn't happen» already told

    class Meta:
        verbose_name = "زيارة مخططة"
        verbose_name_plural = "خطة الزيارات"
        ordering = ["date", "assignee_id", "branch__order", "branch__name"]
        constraints = [models.UniqueConstraint(fields=["date", "branch", "assignee", "kind"], name="one_plan_per_day")]

    def __str__(self):
        return f"{self.assignee} — {self.branch} — {self.date}"


class Target(models.Model):
    """The percentage management wants: for a report, overall or for one section, for every branch (branch empty)
    or for one branch. The most specific one counts (see insights.Targets)."""

    kind = models.CharField("التقرير", max_length=20, default="quality")
    branch = models.ForeignKey(Branch, null=True, blank=True, on_delete=models.CASCADE, related_name="targets",
                               verbose_name="الفرع")   # empty = every branch
    section = models.CharField("القسم", max_length=150, blank=True)   # empty = the report overall
    percent = models.DecimalField("الهدف %", max_digits=4, decimal_places=1)

    class Meta:
        verbose_name = "هدف"
        verbose_name_plural = "الأهداف"
        constraints = [models.UniqueConstraint(fields=["kind", "branch", "section"], name="target_once"),
                       models.UniqueConstraint(fields=["kind", "section"], condition=models.Q(branch__isnull=True),
                                               name="target_once_default")]

    def __str__(self):
        return f"{report_label(self.kind) or self.kind} — {self.branch or 'كل الفروع'} — {self.section or 'الإجمالي'}"
