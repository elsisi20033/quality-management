"""«بنود الإدارات المسؤولة»: the corrective action of a problem in an item another department answers for (e.g. the
delivery items of the quality report). The department writes it, the quality manager reviews it (quality/owned/)."""
from django.conf import settings
from django.db import models

from .departments import Department
from .evaluations import Evaluation, EvaluationLine


class DeptAction(models.Model):
    """One problem of an approved report, in an item whose department isn't the branch: that department's
    corrective action for it."""

    STATES = [("open", "مستني رد الإدارة"), ("sent", "مستني مراجعة مدير الجودة"),
              ("returned", "اترفض ورجع للإدارة"), ("accepted", "اتقبل")]
    FIELDS = ("cause", "immediate", "preventive")   # what the department must write before sending

    evaluation = models.ForeignKey(Evaluation, on_delete=models.CASCADE, related_name="dept_actions")
    line = models.OneToOneField(EvaluationLine, on_delete=models.CASCADE, related_name="dept_action")
    dept = models.ForeignKey(Department, on_delete=models.CASCADE, related_name="actions", verbose_name="الإدارة")
    state = models.CharField("الحالة", max_length=10, choices=STATES, default="open", db_index=True)
    cause = models.TextField("السبب", blank=True)
    immediate = models.TextField("الإجراء الفوري", blank=True)
    preventive = models.TextField("الإجراء الوقائي", blank=True)
    owner = models.CharField("المسؤول", max_length=150, blank=True)
    due = models.DateField("موعد التنفيذ", null=True, blank=True)
    review_note = models.TextField("سبب الرفض", blank=True)
    asked_at = models.DateTimeField("اتبعت للإدارة في", auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    sent_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")
    late_sent = models.BooleanField(default=False)   # the «الإدارة اتأخرت» alert went out once

    class Meta:
        verbose_name = "إجراء بند إدارة"
        verbose_name_plural = "إجراءات بنود الإدارات"
        ordering = ["-asked_at", "id"]

    def __str__(self):
        return f"{self.dept} — {self.line.item_name[:40]}"

    @property
    def waiting_dept(self):
        """The department still has to write (or fix) its action."""
        return self.state in ("open", "returned")

    @property
    def filled(self):
        return all((getattr(self, f) or "").strip() for f in self.FIELDS)
