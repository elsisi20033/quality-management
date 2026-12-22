"""A complaint whose responsibility the call centre put on a department (الإنتاج، المخازن، المشتريات...): that department
owes a corrective action for it (complaints/responsibility.py)."""
from django.conf import settings
from django.db import models

from .complaints import Complaint
from .departments import Department


class ComplaintDeptAction(models.Model):
    """One department asked about one complaint: what it was asked, then the cause and the corrective action it
    wrote. `action` empty = still waiting for the department."""

    complaint = models.ForeignKey(Complaint, on_delete=models.CASCADE, related_name="dept_actions")
    department = models.ForeignKey(Department, on_delete=models.CASCADE, related_name="complaint_actions",
                                   verbose_name="الإدارة")
    note = models.TextField("ملاحظة للإدارة", blank=True)
    asked_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name="+")
    asked_at = models.DateTimeField(auto_now_add=True)
    cause = models.TextField("سبب المشكلة", blank=True)
    action = models.TextField("الإجراء التصحيحي", blank=True)
    written_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    written_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "إجراء إدارة على شكوى"
        verbose_name_plural = "إجراءات الإدارات على الشكاوى"
        ordering = ["asked_at", "id"]
        constraints = [models.UniqueConstraint(fields=["complaint", "department"],
                                               name="one_action_per_complaint_department")]

    def __str__(self):
        return f"{self.department} — شكوى {self.complaint_id}"


class ComplaintReply(models.Model):
    """What a department (e.g. الدليفري) answered on a complaint that went to it (complaints/replies.py)."""

    complaint = models.ForeignKey(Complaint, on_delete=models.CASCADE, related_name="dept_replies")
    department = models.ForeignKey(Department, on_delete=models.CASCADE, related_name="complaint_replies",
                                   verbose_name="الإدارة")
    text = models.TextField("الرد")
    by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                           related_name="+")
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "رد إدارة على شكوى"
        verbose_name_plural = "ردود الإدارات على الشكاوى"
        ordering = ["at", "id"]

    def __str__(self):
        return f"{self.department} — شكوى {self.complaint_id}"
