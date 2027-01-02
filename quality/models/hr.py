"""The link with the HR system: its settings, the copy of its branches and employees kept here, and who had a health
certificate at each visit. The work is done in quality/hr/."""
from django.db import models

from .branches import Branch, Item
from .evaluations import EvaluationLine
from .general import _num

STARTING_RANKS = """المديرين: مدير، نائب مدير
مساعدين المديرين: مساعد مدير، م.مدير
المشرفين: مشرف
الشيفات: شيف
مساعدين الشيفات: مساعد شيف، م.شيف
الكاشير: كاشير
الويترز: ويتر
الدليفري: دليفري، طيار
العمال: عامل، ستيوارد"""


class HrSettings(models.Model):
    """How the HR system is reached, and how the employees show in the report (one row)."""

    enabled = models.BooleanField("الربط مع سيستم الـHR شغال", default=True,
                                  help_text="لو مقفول، بند الشهادات الصحية يرجع زي الأول من غير أسامي.")
    address = models.URLField("عنوان سيستم الـHR", blank=True, help_text="لازم يبدأ بـ https")
    # kept encrypted (spelling/secret.py) and never shown again
    api_key = models.TextField("مفتاح الـAPI", blank=True)
    item = models.ForeignKey(Item, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                             verbose_name="البند اللي تظهر فيه الأسامي")
    auto_rate = models.BooleanField("البند يتقيّم لوحده من الأسامي", default=True,
                                    help_text="لو فيه موظف واحد شهادته مش موجودة، البند يبقى «غير متاح».")
    absent_days = _num("الموظف يبقى «منقطع» بعد كام يوم غياب ورا بعض", 3, 1, 30,
                       "بتتحسب من الحضور في الـHR، والراحات والعطلات مبتتحسبش. المنقطع علامته اختيارية.")
    ranks = models.TextField("ترتيب الوظايف", default=STARTING_RANKS, blank=True,
                             help_text="كل مجموعة في سطر: اسم المجموعة، وبعده : والكلام اللي في المسمى الوظيفي. اللي مش "
                                       "في القايمة بيظهر في الآخر.")
    sync_minutes = _num("نقرا الموظفين من الـHR كل (دقيقة)", 15, 5, 1440)
    wait_seconds = _num("نستنى رد الـHR كام ثانية", 15, 3, 60)
    # written by the app itself (hr/sync.py)
    tried_at = models.DateTimeField(null=True, blank=True, editable=False)
    synced_at = models.DateTimeField(null=True, blank=True, editable=False)
    problem = models.CharField(max_length=300, blank=True, editable=False)

    class Meta:
        verbose_name = "إعدادات الربط مع الـHR"
        verbose_name_plural = "إعدادات الربط مع الـHR"

    def __str__(self):
        return "الربط مع الـHR"

    @classmethod
    def get(cls):
        return cls.objects.order_by("pk").first() or cls.objects.create()


class HrBranch(models.Model):
    """A branch as it is in the HR system, and which branch of this app it is."""

    hr_id = models.PositiveBigIntegerField(unique=True)
    name = models.CharField("الفرع في الـHR", max_length=150)
    branch = models.ForeignKey(Branch, null=True, blank=True, on_delete=models.SET_NULL, related_name="hr_branches",
                               verbose_name="الفرع هنا")

    class Meta:
        verbose_name = "فرع في الـHR"
        verbose_name_plural = "فروع الـHR"
        ordering = ["name"]

    def __str__(self):
        return self.name


class HrEmployee(models.Model):
    """An employee as they are in the HR system now. Only what the list needs is kept: no pay, no phone."""

    WORKS, LEAVE, ABSENT, LEFT, GONE = "works", "leave", "absent", "left", "gone"
    STATES = [(WORKS, "شغال"), (LEAVE, "في إجازة"), (ABSENT, "منقطع"), (LEFT, "ساب الشغل"),
              (GONE, "مش ظاهر في الـHR")]
    HERE = (WORKS, LEAVE, ABSENT)   # still one of the branch's people

    hr_id = models.PositiveBigIntegerField(unique=True)
    code = models.CharField("الكود", max_length=30, blank=True)
    name = models.CharField("الاسم", max_length=150)
    title = models.CharField("المسمى الوظيفي", max_length=100, blank=True)
    hr_branch = models.ForeignKey(HrBranch, on_delete=models.CASCADE, related_name="employees")
    state = models.CharField("الحالة", max_length=10, choices=STATES, default=WORKS)

    class Meta:
        verbose_name = "موظف من الـHR"
        verbose_name_plural = "موظفين الـHR"
        ordering = ["name", "hr_id"]

    def __str__(self):
        return self.name


class HealthCheck(models.Model):
    """Whether one employee's health certificate was there at a visit. It keeps the name, job and branch of that day, so a
    later change in the HR system doesn't change an old report."""

    line = models.ForeignKey(EvaluationLine, on_delete=models.CASCADE, related_name="health_checks")
    hr_id = models.PositiveBigIntegerField(db_index=True)
    code = models.CharField(max_length=30, blank=True)
    name = models.CharField(max_length=150)
    title = models.CharField(max_length=100, blank=True)
    branch_name = models.CharField(max_length=150, blank=True)   # their branch in the HR system that day
    state = models.CharField(max_length=10, choices=HrEmployee.STATES, default=HrEmployee.WORKS)
    there = models.BooleanField(null=True)                       # None: not marked (someone who is absent)

    class Meta:
        verbose_name = "شهادة صحية في تقرير"
        verbose_name_plural = "الشهادات الصحية في التقارير"
        ordering = ["id"]
        constraints = [models.UniqueConstraint(fields=["line", "hr_id"], name="one_health_check_per_person")]

    def __str__(self):
        return self.name
