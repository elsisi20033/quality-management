"""«لاست المنتجات»: the products a branch may run out of, each time one ran out (from … to …), and the settings.
The pages and the bar on top of the app are in quality/stockouts/."""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone

from .branches import Branch
from .general import _num


LONGEST_SPAN = 24 * 60   # minutes: a time alone (without its day) is shown for when it ends


def _minutes(text):
    """«30، 60» → [30, 60]; ValueError when something in it isn't a number."""
    return sorted({int(part) for part in text.replace("،", ",").split(",") if part.strip()})


def check_spans(text):
    try:
        fine = all(1 <= minutes <= LONGEST_SPAN for minutes in _minutes(text))
    except ValueError:
        fine = False
    if not fine:
        raise ValidationError(f"اكتب أرقام بينها فاصلة، كل رقم من 1 لحد {LONGEST_SPAN} دقيقة.")


class ProductGroup(models.Model):
    """A heading the products are shown under («العيش», «المشروبات» …), so the one that ran out is found quickly."""

    name = models.CharField("المجموعة", max_length=60, unique=True)
    order = models.PositiveIntegerField("الترتيب", default=0)

    class Meta:
        verbose_name = "مجموعة منتجات"
        verbose_name_plural = "مجموعات المنتجات"
        ordering = ["order", "name"]

    def __str__(self):
        return self.name


class MenuProduct(models.Model):
    """A product the branches sell, chosen when it runs out (not suppliers.Product: that is what suppliers deliver)."""

    name = models.CharField("المنتج", max_length=150, unique=True)
    group = models.ForeignKey(ProductGroup, null=True, blank=True, on_delete=models.SET_NULL, related_name="products",
                              verbose_name="المجموعة")
    active = models.BooleanField("نشط", default=True)
    order = models.PositiveIntegerField("الترتيب", default=0)

    class Meta:
        verbose_name = "منتج في المنيو"
        verbose_name_plural = "منتجات المنيو"
        ordering = ["order", "name"]

    def __str__(self):
        return self.name


class Stockout(models.Model):
    """One product that ran out in one branch: open until somebody says it is available again. It keeps the product's
    name, so renaming or deleting the product later doesn't change it."""

    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name="stockouts", verbose_name="الفرع")
    product = models.ForeignKey(MenuProduct, null=True, blank=True, on_delete=models.SET_NULL,
                                related_name="stockouts", verbose_name="المنتج")
    product_name = models.CharField("المنتج", max_length=150)
    started_at = models.DateTimeField("خلص من", default=timezone.now, db_index=True)
    # when it is available again by itself (stockouts/ending.py); empty = until somebody says it is
    until = models.DateTimeField("خلصان لحد", null=True, blank=True)
    ended_at = models.DateTimeField("اتوفر", null=True, blank=True)
    reported_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+", verbose_name="اللي بلّغ")
    ended_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name="+", verbose_name="اللي قال إنه اتوفر")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "منتج خلصان"
        verbose_name_plural = "المنتجات الخلصانة"
        ordering = ["-started_at", "-id"]
        constraints = [models.UniqueConstraint(fields=["branch", "product"], condition=Q(ended_at=None),
                                               name="one_open_stockout")]

    def __str__(self):
        return f"{self.product_name} ({self.branch})"

    @property
    def bar_text(self):
        """What the bar on top of the pages says under the branch's name."""
        return self.product_name

    def seconds(self, now=None):
        """How long it was out (until now while it still is)."""
        end = self.ended_at or min(filter(None, (now or timezone.now(), self.until)))
        return max(0, int((end - self.started_at).total_seconds()))

    @property
    def by_itself(self):
        """It ended because its time came, not because somebody said it is back."""
        return bool(self.ended_at and self.until and self.ended_at >= self.until)


class StockoutSettings(models.Model):
    """How the bar and the page work (one row)."""

    enabled = models.BooleanField("التبليغ عن المنتجات الخلصانة شغال", default=True)
    bar_title = models.CharField("عنوان الشريط", max_length=60, default="منتجات خلصانة دلوقتي",
                                 help_text="الشريط اللي بيظهر فوق كل الصفحات عند الكول سنتر.")
    refresh_seconds = _num("الشريط يتحدّث كل (ثانية)", 15, 5, 300)
    bar_products = _num("أقصى عدد منتجات لكل فرع في الشريط", 12, 1, 100, "الباقي بيتفتح من «التفاصيل».")
    can_hide = models.BooleanField("كل واحد يقدر يخفي الشريط عنده", default=True,
                                   help_text="بيفضل منه سطر صغير، وبيرجع لوحده لو منتج جديد خلص.")
    back_hours = _num("أقدم وقت ينفع يتسجل (ساعة)", 12, 1, 48,
                      "لو الفرع بلّغ متأخر، يقدر يكتب إن المنتج خلص من كام ساعة لحد كده.")
    past_days = _num("أقدم لاست خلص ينفع يتسجل (يوم)", 30, 1, 365,
                     "لـ«سجّل لاست حصل قبل كده»: منتج كان خلصان ورجع ومحدش بلّغ وقتها.")
    spans = models.CharField("المدد اللي يختار منها (بالدقايق)", max_length=200, default="30, 60, 120, 180, 240", blank=True,
                             validators=[check_spans],
                             help_text="بينها فاصلة. لو فاضية، اختيار «لمدة محددة» مبيظهرش.")
    page_days = _num("السجل يفتح على آخر (يوم)", 7, 1, 90)

    class Meta:
        verbose_name = "إعدادات المنتجات الخلصانة"
        verbose_name_plural = "إعدادات المنتجات الخلصانة"

    def __str__(self):
        return "لاست المنتجات"

    @property
    def span_minutes(self):
        return _minutes(self.spans)

    @classmethod
    def get(cls):
        return cls.objects.order_by("pk").first() or cls.objects.create()
