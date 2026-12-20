"""Receiving goods: products, suppliers, rejection reasons, and the receiving reports with their photos."""
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models.signals import post_delete
from django.utils import timezone

from .evaluations import _delete_photo_file

# ── supplier / receiving evaluation ─────────────────────────────────────────────────────────────────────────────
# A report made when goods arrive: which product, from which supplier, how much came and how much was turned back,
# why (reasons ticked from a list kept in the settings, plus any other reason written by hand), photos and notes on
# what was accepted. Products, suppliers and rejection reasons are kept in «الإعدادات»; a report keeps their names
# as they were, so renaming or deleting one later doesn't change old reports.

class Product(models.Model):
    name = models.CharField("المنتج", max_length=150, unique=True)
    unit = models.CharField("الوحدة", max_length=30, blank=True)   # كجم، كرتونة، قطعة ...
    active = models.BooleanField("نشط", default=True)
    order = models.PositiveIntegerField("الترتيب", default=0)

    class Meta:
        verbose_name = "منتج"
        verbose_name_plural = "المنتجات"
        ordering = ["order", "name"]

    def __str__(self):
        return self.name


class Supplier(models.Model):
    name = models.CharField("المورد", max_length=150, unique=True)
    phone = models.CharField("التليفون", max_length=30, blank=True)
    contact = models.CharField("المسؤول", max_length=100, blank=True)
    notes = models.CharField("ملاحظات", max_length=300, blank=True)
    active = models.BooleanField("نشط", default=True)
    order = models.PositiveIntegerField("الترتيب", default=0)

    class Meta:
        verbose_name = "مورد"
        verbose_name_plural = "الموردين"
        ordering = ["order", "name"]

    def __str__(self):
        return self.name


# a rejection reason is about food safety or quality; «accept» items are the ticks under «ملاحظات القبول»
REASON_GROUPS = [("safety", "سلامة الغذاء"), ("quality", "الجودة"), ("accept", "ملاحظات القبول")]


REJECT_GROUPS = ("safety", "quality")


class RejectReason(models.Model):
    """A rejection reason (food safety or quality) or an acceptance note, ticked on a supplier evaluation."""

    group = models.CharField("المجموعة", max_length=10, choices=REASON_GROUPS, default="quality")
    name = models.CharField("السبب", max_length=150)
    active = models.BooleanField("نشط", default=True)
    order = models.PositiveIntegerField("الترتيب", default=0)

    class Meta:
        verbose_name = "سبب رفض / ملاحظة قبول"
        verbose_name_plural = "أسباب الرفض وملاحظات القبول"
        ordering = ["order", "id"]
        constraints = [models.UniqueConstraint(fields=["group", "name"], name="one_reason_name_per_group")]

    def __str__(self):
        return self.name


class SupplierReport(models.Model):
    date = models.DateField("التاريخ")
    product = models.ForeignKey(Product, null=True, blank=True, on_delete=models.SET_NULL, verbose_name="المنتج",
                                related_name="reports")
    product_name = models.CharField(max_length=150)
    unit = models.CharField(max_length=30, blank=True)
    supplier = models.ForeignKey(Supplier, null=True, blank=True, on_delete=models.SET_NULL, verbose_name="المورد",
                                 related_name="reports")
    supplier_name = models.CharField(max_length=150)
    total_qty = models.DecimalField("الكمية الإجمالية", max_digits=12, decimal_places=2)
    # rejected for food safety + rejected for quality (kept in rejected_qty too, for totals)
    rejected_safety = models.DecimalField("المرفوض (سلامة غذاء)", max_digits=12, decimal_places=2, default=0)
    rejected_quality = models.DecimalField("المرفوض (جودة)", max_digits=12, decimal_places=2, default=0)
    rejected_qty = models.DecimalField("الكمية المرفوضة", max_digits=12, decimal_places=2, default=0)
    safety_reasons = models.JSONField("أسباب رفض سلامة الغذاء", default=list, blank=True)   # names ticked
    quality_reasons = models.JSONField("أسباب رفض الجودة", default=list, blank=True)
    other_reason = models.TextField("أسباب أخرى", blank=True)
    accept_checks = models.JSONField("ملاحظات القبول", default=list, blank=True)   # names ticked
    acceptance_notes = models.TextField("ملاحظات أخرى مع القبول", blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "تقييم مورد"
        verbose_name_plural = "تقييمات الموردين"
        ordering = ["-date", "-id"]

    def __str__(self):
        return f"{self.supplier_name} — {self.product_name} — {self.date}"

    def save(self, *args, **kwargs):
        self.rejected_qty = (self.rejected_safety or 0) + (self.rejected_quality or 0)
        super().save(*args, **kwargs)

    @property
    def accepted_qty(self):
        return self.total_qty - self.rejected_qty

    def _pct(self, q):
        return (q / self.total_qty * 100).quantize(Decimal("0.1")) if self.total_qty else Decimal("0")

    @property
    def reject_percent(self):
        return self._pct(self.rejected_qty)

    @property
    def safety_percent(self):
        return self._pct(self.rejected_safety)

    @property
    def quality_percent(self):
        return self._pct(self.rejected_quality)


def supplier_photo_path(instance, filename):
    return f"supplier/{timezone.now():%Y/%m}/{filename}"


class SupplierPhoto(models.Model):
    report = models.ForeignKey(SupplierReport, on_delete=models.CASCADE, related_name="photos")
    image = models.ImageField("صورة", upload_to=supplier_photo_path, width_field="width", height_field="height")
    width = models.PositiveIntegerField(null=True, editable=False)
    height = models.PositiveIntegerField(null=True, editable=False)
    size_bytes = models.PositiveIntegerField(default=0)
    original_bytes = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]


post_delete.connect(_delete_photo_file, sender=SupplierPhoto)
