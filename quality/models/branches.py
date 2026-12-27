"""Branches, the items checked in each report and how an item is rated (its scale and score per type of branch)."""
from decimal import Decimal

from django.db import models

from .reports import BUILTIN_DEFAULTS, BUILTIN_SCALES, LOCATION_TYPES, rtype, tone


class Branch(models.Model):
    name = models.CharField("اسم الفرع", max_length=150, unique=True)
    type = models.CharField("النوع", max_length=20, choices=LOCATION_TYPES, default="sales")
    order = models.PositiveIntegerField("الترتيب", default=0)
    active = models.BooleanField("نشط", default=True)
    # where the branch is, and how near (metres) counts as «in the branch» for shifts and visits
    latitude = models.DecimalField("خط العرض", max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField("خط الطول", max_digits=9, decimal_places=6, null=True, blank=True)
    radius_m = models.PositiveIntegerField("نصف القطر (متر)", default=150)
    # empty = it works 24 hours. Set on the settings page of «لاست المنتجات» (quality/stockouts/)
    closes_at = models.TimeField("ميعاد القفل", null=True, blank=True)

    class Meta:
        verbose_name = "فرع"
        verbose_name_plural = "الفروع"
        ordering = ["order", "name"]

    def __str__(self):
        return self.name


class Item(models.Model):
    section = models.CharField("القسم", max_length=150, blank=True)
    name = models.CharField("البند", max_length=500)
    short_name = models.CharField("اسم مختصر (للتقارير)", max_length=120, blank=True)
    order = models.PositiveIntegerField("الترتيب", default=0)
    active = models.BooleanField("نشط", default=True)
    kind = models.CharField("التقرير", max_length=20, default="quality", db_index=True)
    # how the item is rated; empty = the report's default scale
    scale = models.ForeignKey("RatingScale", null=True, blank=True, on_delete=models.SET_NULL, related_name="items",
                              verbose_name="طريقة التقييم")
    # «حرج» (food safety): rated 0 → the operations manager is told at once, without waiting for the approval
    critical = models.BooleanField("بند حرج", default=False)
    # a reading (e.g. a fridge's temperature): the inspector types the number and the rating follows from the
    # allowed range (inside = the top rating, outside = the lowest). Neither limit = rated by choosing as usual.
    min_value = models.DecimalField("أقل قيمة مسموحة", max_digits=8, decimal_places=2, null=True, blank=True)
    max_value = models.DecimalField("أعلى قيمة مسموحة", max_digits=8, decimal_places=2, null=True, blank=True)
    unit = models.CharField("الوحدة", max_length=12, blank=True)
    # «الإدارة المسؤولة عن البند»: empty = the branch. An item of a department (e.g. delivery) shows in the branch's
    # report but isn't counted in the branch's percentage: it makes the department's own percentage, and its
    # corrective action goes to the department (quality/owned/)
    department = models.ForeignKey("Department", null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="owned_items", verbose_name="الإدارة المسؤولة عن البند")

    class Meta:
        verbose_name = "بند"
        verbose_name_plural = "البنود"
        ordering = ["order", "id"]

    def __str__(self):
        return self.name

    @property
    def label(self):
        from ..labels import auto_short
        return self.short_name or auto_short(self.name)

    @property
    def measured(self):
        return self.min_value is not None or self.max_value is not None

    def in_range(self, value):
        return ((self.min_value is None or value >= self.min_value)
                and (self.max_value is None or value <= self.max_value))

    @property
    def range_label(self):
        return range_label(self.min_value, self.max_value, self.unit)


def _num(v):
    """A number kept left-to-right inside Arabic text (so «-18» isn't shown as «18-»)."""
    return "\u2066" + (f"{v.normalize():f}" if isinstance(v, Decimal) else str(v)) + "\u2069"


def range_label(low, high, unit=""):
    """«من 0 لـ 5 °م» / «لحد -18 °م» / «75 °م أو أكتر» (in words: «≤» is mirrored in Arabic text)."""
    u = f" {unit}" if unit else ""
    if low is not None and high is not None:
        return f"من {_num(low)} لـ {_num(high)}{u}"
    if high is not None:
        return f"لحد {_num(high)}{u}"
    if low is not None:
        return f"{_num(low)}{u} أو أكتر"
    return ""


class ItemScope(models.Model):
    """Item X applies to location type Y with max score Z."""
    item = models.ForeignKey(Item, on_delete=models.CASCADE, related_name="scopes", verbose_name="البند")
    location_type = models.CharField("النوع", max_length=20, choices=LOCATION_TYPES)
    max_score = models.DecimalField("الدرجة العظمى", max_digits=6, decimal_places=2)

    class Meta:
        verbose_name = "ربط بند بنوع"
        verbose_name_plural = "ربط البنود بالأنواع"
        constraints = [models.UniqueConstraint(fields=["item", "location_type"], name="one_scope_per_item_type")]

    def __str__(self):
        return f"{self.item} — {self.get_location_type_display()}"


def items_for_type(location_type, kind="quality"):
    """Active items of one report kind for a location type, each carrying that type's max_score and its
    rating scale (`rating`: the item's own, or the report's default)."""
    scopes = (ItemScope.objects.filter(location_type=location_type, item__active=True, item__kind=kind)
              .select_related("item").order_by("item__order", "item__id"))
    scales = Scales()
    checklist = rtype(kind).checklist
    items = []
    for sc in scopes:
        item = sc.item
        item.max_score = Decimal("1") if checklist else sc.max_score   # a checklist: every item counts the same
        item.rating = scales.for_item(item)
        items.append(item)
    return items


class RatingScale(models.Model):
    """A way of rating an item: its options, best first, e.g. 2 مطابق / 1 جزئي / 0 غير مطابق or 1 نعم / 0 لا.
    `options`: [{"value": 0–9, "label": "...", "problem": bool}]. A rating is worth value / the top value;
    a «problem» option needs a note (and on a quality visit a photo and a corrective action)."""

    name = models.CharField("الاسم", max_length=80, unique=True)
    options = models.JSONField("الاختيارات", default=list)
    default_for = models.JSONField("افتراضية لتقارير", default=list, blank=True)   # report kinds
    order = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = "طريقة تقييم"
        verbose_name_plural = "طرق التقييم"
        ordering = ["order", "id"]

    def __str__(self):
        return self.name

    @property
    def opts(self):
        return sorted(self.options, key=lambda o: -o["value"])

    @property
    def values(self):
        return [o["value"] for o in self.opts]

    @property
    def top(self):
        return max(self.values) if self.options else 2

    def option(self, value):
        return next((o for o in self.options if o["value"] == value), None)

    def label(self, value):
        o = self.option(value)
        return o["label"] if o else ""

    def is_problem(self, value):
        o = self.option(value)
        return bool(o and o.get("problem"))

    @property
    def two_way(self):
        """Whether it only says yes (1) or no (0), as «متاح / غير متاح»: the scales a checklist's items may use."""
        return [(o["value"], bool(o.get("problem"))) for o in self.opts] == [(1, False), (0, True)]

    @property
    def choices(self):
        """For templates: each option with its colour."""
        top = self.top
        return [{**o, "tone": tone(o["value"], top)} for o in self.opts]

    @classmethod
    def builtin(cls, code):
        name, options = BUILTIN_SCALES[code]
        return cls(name=name, options=options)


class Scales:
    """The rating scales, read once: the default of each report and each item's own."""

    def __init__(self):
        self.all = {s.pk: s for s in RatingScale.objects.all()}

    def default(self, kind):
        if rtype(kind).checklist:
            return RatingScale.builtin("check")
        found = next((s for s in self.all.values() if kind in (s.default_for or [])), None)
        return found or RatingScale.builtin(BUILTIN_DEFAULTS.get(kind, "compliance"))

    def for_item(self, item):
        own = self.all.get(item.scale_id)
        if own and rtype(item.kind).checklist and not own.two_way:
            own = None
        return own or self.default(item.kind)


def default_scale(kind):
    return Scales().default(kind)
