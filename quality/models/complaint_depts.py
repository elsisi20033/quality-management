"""A complaint whose responsibility the call centre put on a department (الإنتاج، المخازن، المشتريات...): that department
is told, and owes a corrective action for it when the complaint asks for one (complaints/responsibility.py)."""
from django.conf import settings
from django.db import models
from django.utils import timezone

from .complaints import Complaint
from .departments import Department


class ComplaintDeptAction(models.Model):
    """One department asked about one complaint: what it was asked, then the cause and the corrective action it
    wrote. `action` empty = still waiting for the department, if the complaint asks for an action
    (`Complaint.dept_action_required`)."""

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


# who wrote a line of «المتابعات»
REPLY_SIDES = [("dept", "الإدارة"), ("care", "الكول سنتر"), ("branch", "الفرع")]


class ComplaintReply(models.Model):
    """One line of «المتابعات» on a complaint (complaints/replies.py): what a department, the call centre or the branch
    wrote, one after the other, or the result of a call to the customer (`call_result`; `text` is then its note)."""

    complaint = models.ForeignKey(Complaint, on_delete=models.CASCADE, related_name="dept_replies")
    side = models.CharField("مين كتب", max_length=10, choices=REPLY_SIDES, default="dept")
    department = models.ForeignKey(Department, null=True, blank=True, on_delete=models.CASCADE,
                                   related_name="complaint_replies", verbose_name="الإدارة")   # only when side = dept
    call_result = models.CharField("نتيجة مكالمة العميل", max_length=100, blank=True)
    text = models.TextField("الرد", blank=True)
    by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                           related_name="+")
    at = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = "متابعة على شكوى"
        verbose_name_plural = "متابعات الشكاوى"
        ordering = ["at", "id"]

    def __str__(self):
        return f"{self.author} — شكوى {self.complaint_id}"

    @property
    def author(self):
        """The department's name, «الكول سنتر» or «الفرع»."""
        return self.department.name if self.department else self.get_side_display()
