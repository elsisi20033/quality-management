"""«البلاغات»: a branch reports a problem before the visit, to maintenance or (once it is approved) to the
department behind an operations problem: the claims, their photos and log, and their settings (quality/claims/
opens them, follows them and moves the score)."""
from django.conf import settings
from django.db import models
from django.db.models.signals import post_delete
from django.utils import timezone

from .branches import Branch, Item
from .evaluations import _delete_photo_file
from .general import _num


def _claim_kinds():
    return ["quality", "maintenance"]


class ClaimUrgency(models.Model):
    """One choice of «الاستعجال»: how many hours the department has to answer."""

    TONES = [("bad", "أحمر"), ("mid", "أصفر"), ("good", "أخضر")]

    name = models.CharField("الاسم", max_length=40, unique=True)
    hours = _num("الرد خلال (ساعة)", 24, 1, 2000)
    tone = models.CharField("اللون", max_length=5, choices=TONES, default="mid")
    active = models.BooleanField("شغّال", default=True)

    class Meta:
        verbose_name = "درجة استعجال (البلاغات)"
        verbose_name_plural = "درجات الاستعجال (البلاغات)"
        ordering = ["hours", "id"]

    def __str__(self):
        return self.name


class ClaimSettings(models.Model):
    """How the claims work (one row). No maintenance claim can be opened before its department is chosen."""

    enabled = models.BooleanField("البلاغات شغالة", default=True)
    department = models.ForeignKey("Department", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                   verbose_name="إدارة الصيانة",
                                   help_text="الدرجة بتتنقل عليها، وبنودها المفتوحة بتظهر جنب البلاغات.")
    # operations claims: whoever approves them picks the department
    ops_on = models.BooleanField("بلاغات التشغيل شغالة", default=True,
                                 help_text="اللي معاه «البلاغات — يعتمد» بيوافق ويوجّهه للإدارة المسؤولة.")
    ops_departments = models.ManyToManyField("Department", blank=True, related_name="+",
                                             verbose_name="بلاغ التشغيل يتوجّه لـ",
                                             help_text="لو مااخترتش، كل الإدارات تظهر للمدير.")
    approve_hours = _num("الموافقة خلال (ساعة)", 24, 1, 2000, "البلاغ العاجل بياخد مدته الأقصر.")
    # the visit
    score_on = models.BooleanField("درجة العطل المبلّغ عنه تتنقل من الفرع للصيانة", default=True,
                                   help_text="بعد ما المشرف يأكد في الزيارة إنها نفس المشكلة.")
    ops_score_on = models.BooleanField("درجة مشكلة التشغيل تتنقل من الفرع للإدارة المسؤولة", default=True,
                                       help_text="لو البلاغ اتوجّه قبل الزيارة، والمشرف أكّد إنها نفس المشكلة.")
    quality_decides = models.BooleanField(
        "الجودة هي اللي بتحدد البند والتحميل", default=True,
        help_text="أول ما البلاغ يوصل للإدارة، تيم الجودة ومديرهم بيتبلّغوا يحددوا البند المتأثر ويتحمّل على مين. "
                  "لو مقفول، اللي بيفتح البلاغ بيختار البند.")
    kinds = models.JSONField("في تقارير", default=_claim_kinds, blank=True)
    # being late
    working_days = models.BooleanField("أيام الإجازة مش بتتحسب في مهلة الرد", default=False)
    escalate_hours = _num("تصعيد لو فضل متأخر (ساعة)", 24, 1, 2000, "من وقت ما الميعاد يعدي.")
    # opening one
    need_photo = models.BooleanField("لازم صورة للعطل", default=False)
    max_photos = _num("أقصى عدد صور في المرة", 5, 1, 20)
    # the item about documenting the requests: the claims show beside it as ready evidence
    evidence_item = models.ForeignKey(Item, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                      verbose_name="بند «توثيق طلبات الصيانة»",
                                      help_text="عدد بلاغات الفرع بيظهر جنبه للمشرف كإثبات جاهز.")
    evidence_days = _num("بلاغات آخر (يوم) كإثبات", 30, 1, 365)

    class Meta:
        verbose_name = "إعدادات البلاغات"
        verbose_name_plural = "إعدادات البلاغات"

    def __str__(self):
        return "البلاغات"

    @classmethod
    def get(cls):
        return cls.objects.select_related("department").order_by("pk").first() or cls.objects.create()


class Claim(models.Model):
    """One problem a branch reported, until the branch confirms it is solved. A maintenance claim goes straight to
    maintenance; an operations one waits for approval, and whoever approves sends it to a department."""

    KINDS = [("maintenance", "صيانة"), ("operations", "تشغيل")]
    STATES = [("approve", "مستني الموافقة"), ("info", "محتاج تفاصيل من صاحبه"),
              ("new", "مستني رد الإدارة"), ("working", "جاري التنفيذ"), ("parts", "مستني قطعة غيار"),
              ("fixed", "اتحل، مستني التأكيد"), ("closed", "اتقفل"), ("rejected", "اترفض")]
    WITH_DEPT = ("new", "working", "parts")   # the department still has to do something
    TIMED = ("approve", *WITH_DEPT)           # somebody has to answer before `deadline`

    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name="claims", verbose_name="الفرع")
    kind = models.CharField("النوع", max_length=12, choices=KINDS, default="maintenance")
    # operations only: the department it was sent to (empty until then), and the one the opener suggested
    dept = models.ForeignKey("Department", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                             verbose_name="الإدارة المسؤولة")
    suggested = models.ForeignKey("Department", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                  verbose_name="الجهة المقترحة")
    routed_at = models.DateTimeField(null=True, blank=True)   # when it was first approved
    equipment = models.CharField("المعدة أو المكان", max_length=120)
    problem = models.TextField("المشكلة")
    interim = models.TextField("التصرف المؤقت لحد الإصلاح", blank=True)
    # the item of the report the fault affects: chosen by the quality team (or the opener, see ClaimSettings)
    item = models.ForeignKey(Item, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                             verbose_name="البند المتأثر")
    # who its score counts on, as the quality team decided (claims/charge.py); empty: not decided yet
    charge = models.CharField("يتحمّل على", max_length=6, choices=[("branch", "الفرع"), ("dept", "إدارة")], blank=True)
    charge_dept = models.ForeignKey("Department", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                    verbose_name="الإدارة المتحمّلة")
    charged_at = models.DateTimeField(null=True, blank=True)
    charged_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    urgency = models.ForeignKey(ClaimUrgency, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                verbose_name="الاستعجال")
    urgency_name = models.CharField(max_length=40, blank=True)   # kept if the choice is deleted later
    state = models.CharField("الحالة", max_length=8, choices=STATES, default="new", db_index=True)
    opened_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    opened_at = models.DateTimeField("اتفتح", default=timezone.now)
    due = models.DateField("ميعاد الإصلاح", null=True, blank=True)   # set by maintenance
    deadline = models.DateTimeField(null=True, blank=True)   # to answer at first, then the end of the `due` day
    late_step = models.PositiveSmallIntegerField(default=0)   # 1 = told it is late, 2 = told those above too
    fixed_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    reopened = models.PositiveSmallIntegerField(default=0)    # times the branch said it wasn't fixed

    class Meta:
        verbose_name = "بلاغ"
        verbose_name_plural = "البلاغات"
        ordering = ["-opened_at", "-id"]

    def __str__(self):
        return f"بلاغ {self.branch} — {self.equipment}"

    @property
    def is_ops(self):
        return self.kind == "operations"

    @property
    def with_dept(self):
        return self.state in self.WITH_DEPT

    @property
    def side(self):
        """Who it waits on or counts on, in words: «الصيانة», the department's name, or the approval."""
        if not self.is_ops:
            return "الصيانة"
        return self.dept.name if self.dept else "الموافقة"

    @property
    def charged_to(self):
        """Who its score counts on, in words («الفرع», a department's name), or "" before the quality team decides."""
        if self.charge == "dept":
            return self.charge_dept.name if self.charge_dept else self.side
        return "الفرع" if self.charge else ""

    @property
    def state_label(self):
        return f"مستني رد {self.side}" if self.state == "new" else self.get_state_display()

    @property
    def late(self):
        return bool(self.state in self.TIMED and self.deadline and self.deadline < timezone.now())

    @property
    def tone(self):
        return self.urgency.tone if self.urgency else "mid"

    @property
    def opener(self):
        u = self.opened_by
        return (u.first_name or u.username) if u else "مستخدم محذوف"


def claim_photo_path(instance, filename):
    return f"claims/{timezone.now():%Y/%m}/{filename}"


class ClaimPhoto(models.Model):
    """A photo of the fault, or (`after`) of the repair."""

    claim = models.ForeignKey(Claim, on_delete=models.CASCADE, related_name="photos")
    after = models.BooleanField(default=False)
    image = models.ImageField("صورة", upload_to=claim_photo_path, width_field="width", height_field="height")
    width = models.PositiveIntegerField(null=True, editable=False)
    height = models.PositiveIntegerField(null=True, editable=False)
    size_bytes = models.PositiveIntegerField(default=0)
    original_bytes = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]


post_delete.connect(_delete_photo_file, sender=ClaimPhoto)


class ClaimEvent(models.Model):
    """One line of a claim's log: who did what, and when."""

    claim = models.ForeignKey(Claim, on_delete=models.CASCADE, related_name="events")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                             related_name="+")
    text = models.CharField(max_length=500)
    at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["at", "id"]
