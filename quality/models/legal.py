"""Legal affairs («الشؤون القانونية › المحاضر»): the reports written against the branches (محاضر), the ruling of each
court degree, and the two lists the rulings are recorded with. The pages are in quality/legal/."""
import re

from django.conf import settings
from django.db import models

from .branches import Branch


class LegalPenalty(models.Model):
    """A penalty a ruling may hold (الغرامة، الغلق، الحبس …) and what its amount is counted in."""

    name = models.CharField("العقوبة", max_length=60, unique=True)
    units = models.CharField("بتتحسب بإيه", max_length=120, default="جنيه",
                             help_text="وحدة واحدة، أو كذا وحدة وبينهم فاصلة: يوم، أسبوع، شهر، سنة")
    may_be_open = models.BooleanField("ينفع تبقى مدة مفتوحة", default=False)
    order = models.PositiveSmallIntegerField("الترتيب", default=0)
    active = models.BooleanField("شغّال", default=True)

    class Meta:
        verbose_name = "عقوبة (المحاضر)"
        verbose_name_plural = "عقوبات المحاضر"
        ordering = ["order", "id"]

    def __str__(self):
        return self.name

    @property
    def unit_list(self):
        return [unit.strip() for unit in re.split("[،,]", self.units) if unit.strip()]


class LegalEnding(models.Model):
    """How a ruling may end with no penalty at all (البراءة، إيقاف العقوبة)."""

    name = models.CharField("الاسم", max_length=60, unique=True)
    order = models.PositiveSmallIntegerField("الترتيب", default=0)
    active = models.BooleanField("شغّال", default=True)

    class Meta:
        verbose_name = "نهاية حكم من غير عقوبة (المحاضر)"
        verbose_name_plural = "نهايات الحكم من غير عقوبة"
        ordering = ["order", "id"]

    def __str__(self):
        return self.name


class LegalCase(models.Model):
    """One محضر. A ruling keeps the names as they were chosen, so changing the lists later changes no old record.

    `first_penalties` / `second_penalties`: [{"name", "value" (text, "" when open), "unit", "open"}]."""

    WAITING, FIRST, SECOND = "waiting", "first", "second"
    STAGES = [(WAITING, "مستني الجلسة"), (FIRST, "حكم أول درجة"), (SECOND, "حكم تاني درجة")]
    DEGREES = [(FIRST, "حكم أول درجة"), (SECOND, "حكم تاني درجة")]

    made_on = models.DateField("تاريخ تحرير المحضر")
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="legal_cases", verbose_name="الفرع")
    kind = models.CharField("نوع القضية", max_length=200)
    authority = models.CharField("الجهة المحررة", max_length=200)
    partial_no = models.CharField("رقم القضية: الجزئي", max_length=60, blank=True)
    appeal_no = models.CharField("رقم القضية: المستأنف", max_length=60, blank=True)
    hearing_on = models.DateField("تاريخ الجلسة", null=True, blank=True)
    first_text = models.TextField("نص حكم أول درجة", blank=True)
    first_ending = models.CharField("حكم أول درجة انتهى بـ", max_length=60, blank=True)
    first_penalties = models.JSONField("عقوبات أول درجة", default=list, blank=True)
    second_text = models.TextField("نص حكم تاني درجة", blank=True)
    second_ending = models.CharField("حكم تاني درجة انتهى بـ", max_length=60, blank=True)
    second_penalties = models.JSONField("عقوبات تاني درجة", default=list, blank=True)
    stage = models.CharField("الحالة", max_length=10, choices=STAGES, default=WAITING, editable=False, db_index=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "محضر"
        verbose_name_plural = "المحاضر"
        ordering = ["-made_on", "-id"]

    def __str__(self):
        return f"{self.branch}: {self.kind}"

    def save(self, *args, **kwargs):
        given = [ruling["degree"] for ruling in self.rulings if ruling["given"]]
        self.stage = given[-1] if given else self.WAITING   # the latest ruling there is
        super().save(*args, **kwargs)

    @property
    def rulings(self):
        """Both degrees, for the pages: what was ruled, and whether there is a ruling yet."""
        out = []
        for degree, title in self.DEGREES:
            text, ending, penalties = (getattr(self, f"{degree}_{part}") for part in ("text", "ending", "penalties"))
            out.append({"degree": degree, "title": title, "text": text, "ending": ending, "penalties": penalties,
                        "given": bool(text or ending or penalties)})
        return out

    @property
    def result(self):
        """The latest ruling in a word («البراءة» or «الغرامة، المصاريف»); empty before any, or with only its text."""
        last = next((r for r in reversed(self.rulings) if r["given"]), None)
        return (last["ending"] or "، ".join(p["name"] for p in last["penalties"])) if last else ""

    @property
    def tone(self):
        """The color of its badge: green with no penalty, red with one, yellow while it isn't known."""
        last = next((r for r in reversed(self.rulings) if r["given"]), None)
        if last is None or not (last["ending"] or last["penalties"]):
            return "mid"
        return "good" if last["ending"] else "bad"
