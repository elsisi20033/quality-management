"""Departments (الإدارات): the company's departments (الجودة، التشغيل، الدليفري، الكول سنتر...), each with the jobs
(Role) that belong to it. A department is data: it is added, renamed and switched off from «الهيكل التنظيمي». This is
the only list of departments: reports, items, cause types and customer complaints all point to it."""
from django.db import models
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver


class Department(models.Model):
    """One department of the company. Its jobs point to it (`Role.department`); a job with no department is
    above all departments (مدير النظام، الإدارة العليا)."""

    name = models.CharField("اسم الإدارة", max_length=80, unique=True)
    icon = models.CharField("أيقونة", max_length=8, blank=True)
    help = models.CharField("وصف", max_length=200, blank=True)
    active = models.BooleanField("شغّالة", default=True)
    order = models.PositiveIntegerField("الترتيب", default=0)
    # the permissions a new job in this department starts with (ticked for it, then changed on the job's page)
    caps = models.JSONField("صلاحيات البداية للوظايف الجديدة", default=list, blank=True)
    # customer complaints (complaints/receiving.py): whether they may go to it, and who hears of them: job codes,
    # «dept:<id>» (a whole department), «@branch» and «@ops» (complaints/telling.py)
    takes_complaints = models.BooleanField("بتستقبل شكاوى العملاء", default=False)
    # may its people write a reply on the complaints that go to it (complaints/replies.py)
    replies_complaints = models.BooleanField("بترد على الشكوى", default=False)
    complaint_roles = models.JSONField("مين يوصله إشعار الشكوى", default=list, blank=True)

    class Meta:
        verbose_name = "إدارة"
        verbose_name_plural = "الإدارات"
        ordering = ["order", "id"]

    def __str__(self):
        return f"{self.icon} {self.name}".strip()


@receiver(post_save, sender=Department)
@receiver(post_delete, sender=Department)
def _departments_changed(sender, **kwargs):
    """The cached jobs and report types carry their department: read them again (deleting a department empties
    theirs)."""
    from ..permissions import forget_roles
    from .reports import forget_report_types
    forget_roles()
    forget_report_types()
