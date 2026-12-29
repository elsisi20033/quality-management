"""«أوردرات العيش»: the breads in their groups, the orders of the day (each with its delivery time and its deadline), the
fixed schedule of every branch, what each branch asked for, and the settings. The pages are in quality/bakery/."""
import datetime

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from .branches import Branch
from .general import _num
from .reports import WEEK_ORDER, WEEKDAYS

SATURDAY = 5   # the first day of the week, as Python counts the days (Monday = 0)


class BreadGroup(models.Model):
    """A group of breads («فينيسيا»: كايزر، باجت). An order may be for some groups only."""

    name = models.CharField("المجموعة", max_length=60, unique=True)
    order = models.PositiveIntegerField("الترتيب", default=0)

    class Meta:
        verbose_name = "مجموعة عيش"
        verbose_name_plural = "مجموعات العيش"
        ordering = ["order", "pk"]

    def __str__(self):
        return self.name


class BreadType(models.Model):
    """A kind of bread the branches order («شامي», «حبة كاملة»)."""

    group = models.ForeignKey(BreadGroup, null=True, blank=True, on_delete=models.SET_NULL, related_name="breads", verbose_name="المجموعة")
    name = models.CharField("نوع العيش", max_length=60, unique=True)
    unit = models.CharField("بيتعد بالـ", max_length=20, default="رغيف", help_text="رغيف، كيس، طاولة …")
    active = models.BooleanField("نشط", default=True)
    order = models.PositiveIntegerField("الترتيب", default=0)

    class Meta:
        verbose_name = "نوع عيش"
        verbose_name_plural = "أنواع العيش"
        ordering = ["group__order", "group", "order", "pk"]

    def __str__(self):
        return self.name


class BakeryRound(models.Model):
    """One of the day's orders: delivered at `time`, and closed for changes at `deadline` (the last time the clock shows
    it before the delivery: 01:00 for 06:00 is the same night, 22:00 for 06:00 is the evening before)."""

    name = models.CharField("اسم الأوردر", max_length=40, blank=True)   # «الفينيسيا»; empty: called by its time alone
    time = models.TimeField("ميعاد الأوردر")
    deadline = models.TimeField("آخر ميعاد للتعديل")
    groups = models.ManyToManyField(BreadGroup, blank=True, related_name="rounds", verbose_name="المجموعات")   # none: every bread
    to_store = models.BooleanField("بيروح للمخزن مش للفرن", default=False)
    # an order closed a day before its delivery has to show earlier than the others; empty: as in the settings
    opens_hours = models.PositiveIntegerField("يظهر قبل التسليم بـ (ساعة)", null=True, blank=True,
                                              validators=[MinValueValidator(1), MaxValueValidator(168)])
    fixed = models.BooleanField("ليه جدول ثابت", default=False)
    active = models.BooleanField("شغال", default=True)

    class Meta:
        verbose_name = "ميعاد أوردر عيش"
        verbose_name_plural = "مواعيد أوردرات العيش"
        ordering = ["time", "name"]
        constraints = [models.UniqueConstraint(fields=["time", "name"], name="one_round_per_time_and_name",
                                               violation_error_message="فيه أوردر تاني في نفس الميعاد. اكتب اسم للأوردر ده.")]

    @property
    def label(self):
        """What people call it: «6 صباحا», «الفينيسيا 12 ظهرا»."""
        from ..bakery.times import order_label   # here: the bread pages import the models
        return order_label(self.name, self.time)

    def __str__(self):
        return f"أوردر {self.name} {self.time:%H:%M}" if self.name else f"أوردر {self.time:%H:%M}"


class BreadStanding(models.Model):
    """The fixed schedule: how much of a bread a branch gets in an order on one day of the week, unless it changes it."""

    round = models.ForeignKey(BakeryRound, on_delete=models.CASCADE, related_name="standing", verbose_name="الأوردر")
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name="+", verbose_name="الفرع")
    bread = models.ForeignKey(BreadType, on_delete=models.CASCADE, related_name="+", verbose_name="نوع العيش")
    weekday = models.PositiveSmallIntegerField("اليوم", default=SATURDAY, choices=[(d, WEEKDAYS[d]) for d in WEEK_ORDER])
    quantity = models.PositiveIntegerField("الكمية", default=0)

    class Meta:
        verbose_name = "كمية في جدول العيش الثابت"
        verbose_name_plural = "جدول العيش الثابت"
        constraints = [models.UniqueConstraint(fields=["round", "branch", "bread", "weekday"], name="one_standing_quantity_a_day")]

    def __str__(self):
        return f"{self.round}، {self.branch}، {self.bread}، {self.get_weekday_display()}"


class BakeryBatch(models.Model):
    """One order of one day, of all the branches. Made when the first branch changes it, or when its deadline comes.
    Once `closed_at` is written nothing in it changes: its times and quantities stay as the bakery was told."""

    round = models.ForeignKey(BakeryRound, null=True, blank=True, on_delete=models.SET_NULL, related_name="batches",
                              verbose_name="الأوردر")
    # as the order was when it closed: its time may be changed or deleted afterwards
    name = models.CharField("اسم الأوردر", max_length=40, blank=True)
    to_store = models.BooleanField("للمخزن", default=False)
    day = models.DateField("اليوم", db_index=True)
    deliver_at = models.DateTimeField("ميعاد التسليم", db_index=True)
    deadline_at = models.DateTimeField("آخر ميعاد")
    closed_at = models.DateTimeField("اتقفل", null=True, blank=True)
    reminded_at = models.DateTimeField("الفروع اتنبهت", null=True, blank=True)

    class Meta:
        verbose_name = "أوردر عيش ليوم"
        verbose_name_plural = "أوردرات العيش"
        ordering = ["deliver_at"]
        constraints = [models.UniqueConstraint(fields=["round", "day"], name="one_batch_per_round_and_day")]

    def __str__(self):
        return f"أوردر عيش {self.day}"


class BreadOrder(models.Model):
    """What one branch gets in a batch. `saved_by` is empty when nobody touched it: the fixed schedule went as it is."""

    batch = models.ForeignKey(BakeryBatch, on_delete=models.CASCADE, related_name="orders", verbose_name="الأوردر")
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name="bread_orders", verbose_name="الفرع")
    saved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name="+", verbose_name="اللي أكد الكمية")
    saved_at = models.DateTimeField("اتأكد", null=True, blank=True)

    class Meta:
        verbose_name = "أوردر عيش لفرع"
        verbose_name_plural = "أوردرات عيش الفروع"
        constraints = [models.UniqueConstraint(fields=["batch", "branch"], name="one_bread_order_per_branch")]

    def __str__(self):
        return f"{self.batch}، {self.branch}"


class BreadOrderLine(models.Model):
    """The quantity of one bread. It keeps the bread's name and unit, so changing the list later doesn't change it, and
    what the fixed schedule said (`standing`), to show what the branch changed."""

    order = models.ForeignKey(BreadOrder, on_delete=models.CASCADE, related_name="lines", verbose_name="الأوردر")
    bread = models.ForeignKey(BreadType, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                              verbose_name="نوع العيش")
    bread_name = models.CharField("نوع العيش", max_length=60)
    unit = models.CharField("بيتعد بالـ", max_length=20, blank=True)
    quantity = models.PositiveIntegerField("الكمية", default=0)
    standing = models.PositiveIntegerField("في الجدول الثابت", default=0)

    class Meta:
        verbose_name = "كمية في أوردر عيش"
        verbose_name_plural = "كميات أوردرات العيش"
        ordering = ["pk"]
        constraints = [models.UniqueConstraint(fields=["order", "bread"], name="one_line_per_bread")]

    def __str__(self):
        return f"{self.bread_name}: {self.quantity}"


class BakerySettings(models.Model):
    """How the bread orders work (one row)."""

    enabled = models.BooleanField("أوردرات العيش شغالة", default=True,
                                  help_text="لو مقفولة: الفروع مبتطلبش، والفرن مبيوصلوش تنبيه.")
    alert_pdf = models.BooleanField("تنبيه الفرن يفتح تقرير PDF", default=True,
                                    help_text="التقرير فيه المطلوب لكل فرع. لو مقفولة: التنبيه يفتح صفحة «المطلوب من الفرن».")
    remind_minutes = _num("نبّه الفرع قبل الديدلاين بـ (دقيقة)", 30, 5, 240,
                          "لمدير الفرع ومساعده، لو محدش منهم عمل الأوردر. تقدر توقفه من التنبيهات تحت.")
    ahead_hours = _num("الأوردرات تظهر قبلها بـ (ساعة)", 24, 6, 168,
                       "24 = كل أوردر يظهر مرة واحدة. زوّدها لو الفروع عايزة تطلب لأيام قدام.")
    most = _num("أقصى كمية في الخانة", 5000, 1, 100000, "علشان رقم زيادة بالغلط ميوصلش الفرن.")
    day_start = models.TimeField("يوم الشغل يبدأ الساعة", default=datetime.time(5),
                                 help_text="أوردر قبل الساعة دي (زي 12 ليلا) بيتحسب على اليوم اللي قبله.")

    class Meta:
        verbose_name = "إعدادات أوردرات العيش"
        verbose_name_plural = "إعدادات أوردرات العيش"

    def __str__(self):
        return "أوردرات العيش"

    @classmethod
    def get(cls):
        return cls.objects.order_by("pk").first() or cls.objects.create()
