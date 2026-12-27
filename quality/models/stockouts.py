"""«المنتجات الخلصانة»: the products a branch may run out of, each time one ran out (from … to …), and the settings.
The pages and the bar on top of the app are in quality/stockouts/."""
from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from .branches import Branch
from .general import _num


class MenuProduct(models.Model):
    """A product the branches sell, chosen when it runs out (not suppliers.Product: that is what suppliers deliver)."""

    name = models.CharField("المنتج", max_length=150, unique=True)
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

    def seconds(self, now=None):
        """How long it was out (until now while it still is)."""
        return max(0, int(((self.ended_at or now or timezone.now()) - self.started_at).total_seconds()))


class StockoutSettings(models.Model):
    """How the bar and the page work (one row)."""

    enabled = models.BooleanField("التبليغ عن المنتجات الخلصانة شغال", default=True)
    bar_title = models.CharField("عنوان الشريط", max_length=60, default="منتجات خلصانة دلوقتي",
                                 help_text="الشريط الكبير اللي بيظهر فوق كل الصفحات عند الكول سنتر.")
    refresh_seconds = _num("الشريط يتحدّث كل (ثانية)", 15, 5, 300)
    bar_products = _num("أقصى عدد منتجات لكل فرع في الشريط", 12, 1, 100, "الباقي بيتفتح من «التفاصيل».")
    back_hours = _num("أقدم وقت ينفع يتسجل (ساعة)", 12, 1, 48,
                      "لو الفرع بلّغ متأخر، يقدر يكتب إن المنتج خلص من كام ساعة لحد كده.")
    page_days = _num("السجل يفتح على آخر (يوم)", 7, 1, 90)

    class Meta:
        verbose_name = "إعدادات المنتجات الخلصانة"
        verbose_name_plural = "إعدادات المنتجات الخلصانة"

    def __str__(self):
        return "المنتجات الخلصانة"

    @classmethod
    def get(cls):
        return cls.objects.order_by("pk").first() or cls.objects.create()
