"""«البلاغات»: a branch reports a problem before the visit, to maintenance, to human resources (a staff problem) or to
the department behind an operations problem: the claims, the ones sent together, their photos and log, and their
settings (quality/claims/ opens them, follows them and moves the score)."""
from django.conf import settings
from django.db import models
from django.db.models.signals import post_delete
from django.utils import timezone
from django.utils.functional import cached_property

from ..page_memo import once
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
    urgent = models.BooleanField("عاجل", default=False)   # may skip the approval (ClaimPolicy.urgent_skips)
    active = models.BooleanField("شغّال", default=True)

    class Meta:
        verbose_name = "درجة استعجال (البلاغات)"
        verbose_name_plural = "درجات الاستعجال (البلاغات)"
        ordering = ["hours", "id"]

    def __str__(self):
        return self.name


class ClaimStaffProblem(models.Model):
    """One choice of «نوع المشكلة» in a staff claim: not enough people, absence, training …"""

    name = models.CharField("الاسم", max_length=40, unique=True)
    order = models.PositiveSmallIntegerField("الترتيب", default=0)
    active = models.BooleanField("شغّال", default=True)

    class Meta:
        verbose_name = "نوع مشكلة عمالة (البلاغات)"
        verbose_name_plural = "أنواع مشاكل العمالة (البلاغات)"
        ordering = ["order", "id"]

    def __str__(self):
        return self.name


class MaintenanceType(models.Model):
    """One choice of «نوع الصيانة»: structural work (for the maintenance company) or work inside the branch. The
    maintenance manager picks one for every problem that waits on them (quality/maint/)."""

    name = models.CharField("الاسم", max_length=40, unique=True)
    order = models.PositiveSmallIntegerField("الترتيب", default=0)
    active = models.BooleanField("شغّال", default=True)

    class Meta:
        verbose_name = "نوع صيانة"
        verbose_name_plural = "أنواع الصيانة"
        ordering = ["order", "id"]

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
    # staff claims: they go to human resources, and only the people concerned see them (claims/staff.py)
    staff_on = models.BooleanField("بلاغات العمالة شغالة", default=True,
                                   help_text="بيشوفها الفرع، واللي بيوافق عليها، والموارد البشرية بس.")
    hr_department = models.ForeignKey("Department", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                      verbose_name="إدارة الموارد البشرية",
                                      help_text="من غيرها بلاغ العمالة مش بيظهر للفروع.")
    # the visit
    score_on = models.BooleanField("درجة العطل المبلّغ عنه تتنقل من الفرع للصيانة", default=True,
                                   help_text="بعد ما المشرف يأكد في الزيارة إنها نفس المشكلة.")
    ops_score_on = models.BooleanField("درجة مشكلة التشغيل تتنقل من الفرع للإدارة المسؤولة", default=True,
                                       help_text="لو البلاغ اتوجّه قبل الزيارة، والمشرف أكّد إنها نفس المشكلة.")
    moved_in_level = models.BooleanField(
        "المشاكل المنقولة تدخل في نسبة الإدارة", default=False,
        help_text="لو مقفول، بتظهر للإدارة كبنود محتاجة شغل من غير نسبة. في الحالتين مش بتتخصم من الفرع.")
    quality_decides = models.BooleanField(
        "الجودة هي اللي بتحدد البند والتحميل", default=True,
        help_text="أول ما البلاغ يوصل للإدارة، تيم الجودة ومديرهم بيتبلّغوا يحددوا البند المتأثر ويتحمّل على مين. "
                  "لو مقفول، اللي بيفتح البلاغ بيختار البند.")
    many_items = models.BooleanField("ينفع يتحدد أكتر من بند للبلاغ", default=True,
                                     help_text="كل البنود بتتحمّل على نفس الجهة. لو مقفول، بند واحد بس.")
    suggest_items = _num("عدد البنود المقترحة للجودة", 3, 0, 10,
                         "الأقرب لكلام البلاغ وللي اتحدد قبل كده. صفر = من غير اقتراحات.")
    charge_moves = models.BooleanField(
        "البلاغ يتحوّل للإدارة اللي اتحمّلت عليها", default=True,
        help_text="هي اللي ترد عليه، طالما الإدارة الأولى لسه ماردتش. لو مقفول، يفضل عند الإدارة الأولى.")
    kinds = models.JSONField("في تقارير", default=_claim_kinds, blank=True)
    # being late
    working_days = models.BooleanField("أيام الإجازة مش بتتحسب في مهلة الرد", default=False)
    # opening one
    need_photo = models.BooleanField("لازم صورة للعطل", default=False)
    max_photos = _num("أقصى عدد صور في المرة", 5, 1, 20)
    max_problems = _num("أقصى عدد مشاكل في البلاغ المجمع", 10, 1, 30)
    # the item about documenting the requests: the claims show beside it as ready evidence
    evidence_item = models.ForeignKey(Item, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                      verbose_name="بند «توثيق طلبات الصيانة»",
                                      help_text="عدد بلاغات الفرع بيظهر جنبه للمشرف كإثبات جاهز.")
    evidence_days = _num("بلاغات آخر (يوم) كإثبات", 30, 1, 365)
    # sorting the maintenance problems by type, and the report of them (quality/maint/)
    sort_remember = models.BooleanField("المشكلة المتكررة تاخد نفس نوع آخر مرة", default=True,
                                        help_text="لو نفس البند ظهر تاني في زيارة جديدة لنفس الفرع.")
    report_note = models.TextField("كلام يظهر في أول التقرير", blank=True,
                                   help_text="مثلاً: برجاء المعاينة وتحديد ميعاد التنفيذ.")
    report_photos = _num("أقصى عدد صور لكل مشكلة في التقرير", 3, 0, 20, "صفر = من غير صور.")
    report_most = _num("أقصى عدد مشاكل في التقرير", 300, 10, 2000)

    class Meta:
        verbose_name = "إعدادات البلاغات"
        verbose_name_plural = "إعدادات البلاغات"

    def __str__(self):
        return "البلاغات"

    @classmethod
    def get(cls):
        return once("claim settings", lambda: cls.objects.select_related("department", "hr_department").order_by("pk")
                    .first() or cls.objects.create())


CLAIM_KINDS = [("maintenance", "صيانة"), ("operations", "تشغيل"), ("staff", "عمالة")]


def _claim_policy_start(kind):
    """How a kind starts, until it is changed on its settings page."""
    return {"urgent_skips": kind == "maintenance"}


class ClaimPolicy(models.Model):
    """The steps of one kind of claim (one row per kind): its approval, its department's work, the branch's word."""

    kind = models.CharField("النوع", max_length=12, choices=CLAIM_KINDS, unique=True)
    approve = models.BooleanField("البلاغ يستنى اعتماد", default=True,
                                  help_text="لو مقفول، بيروح للإدارة المسؤولة على طول.")
    urgent_skips = models.BooleanField("العاجل يعدّي من غير اعتماد", default=False,
                                       help_text="بيوصل للإدارة فوراً، والمعتمد بيوصله تنبيه.")
    jobs = models.JSONField("مين بيعتمد", default=list, blank=True,
                            help_text="لو مااخترتش، كل اللي معاه صلاحية «البلاغات: يعتمد» في الفرع.")
    approve_hours = _num("الاعتماد خلال (ساعة)", 24, 1, 2000, "البلاغ العاجل بياخد مدته الأقصر.")
    escalate_hours = _num("تصعيد لو فضل متأخر (ساعة)", 24, 1, 2000, "من وقت ما الميعاد يعدي.")
    photo_after = models.BooleanField("صورة بعد الحل", default=False, help_text="لازم قبل ما المشكلة تتعلّم إنها اتحلت.")
    branch_confirms = models.BooleanField("الفرع يأكد إن المشكلة اتحلت", default=True,
                                          help_text="لو مقفول، البلاغ بيتقفل أول ما الإدارة تحل المشكلة.")

    class Meta:
        verbose_name = "خطوات اعتماد البلاغات"
        verbose_name_plural = "خطوات اعتماد البلاغات"

    def __str__(self):
        return f"بلاغات {self.get_kind_display()}"

    @classmethod
    def get(cls, kind):
        return once(("claim policy", kind),
                    lambda: cls.objects.get_or_create(kind=kind, defaults=_claim_policy_start(kind))[0])


class ClaimBatch(models.Model):
    """Claims a branch sent together («بلاغ مجمع»). Each one keeps its own department, time and steps."""

    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name="+", verbose_name="الفرع")
    opened_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    opened_at = models.DateTimeField("اتفتح", default=timezone.now)

    class Meta:
        verbose_name = "بلاغ مجمع"
        verbose_name_plural = "البلاغات المجمعة"

    def __str__(self):
        return f"بلاغ مجمع {self.branch}"


class Claim(models.Model):
    """One problem a branch reported, until the branch confirms it is solved. Whoever approves its kind sends it to a
    department: maintenance, human resources (staff), or the one they pick (operations). ClaimPolicy says which kinds
    wait for that."""

    KINDS = CLAIM_KINDS
    ICONS = {"maintenance": "🛠", "operations": "⚙️", "staff": "👥"}
    STATES = [("approve", "مستني الموافقة"), ("info", "محتاج تفاصيل من صاحبه"),
              ("new", "مستني رد الإدارة"), ("working", "جاري التنفيذ"), ("parts", "مستني قطعة غيار"),
              ("fixed", "اتحل، مستني التأكيد"), ("closed", "اتقفل"), ("rejected", "اترفض")]
    WITH_DEPT = ("new", "working", "parts")   # the department still has to do something
    TIMED = ("approve", *WITH_DEPT)           # somebody has to answer before `deadline`

    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name="claims", verbose_name="الفرع")
    kind = models.CharField("النوع", max_length=12, choices=KINDS, default="maintenance")
    batch = models.ForeignKey(ClaimBatch, null=True, blank=True, on_delete=models.SET_NULL, related_name="claims",
                              verbose_name="البلاغ المجمع")
    # the department it was sent to (empty until then; maintenance: only when it was handed to another one). `suggested` (operations): the opener's idea
    dept = models.ForeignKey("Department", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                             verbose_name="الإدارة المسؤولة")
    suggested = models.ForeignKey("Department", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                  verbose_name="الجهة المقترحة")
    routed_at = models.DateTimeField(null=True, blank=True)   # when it was first approved
    equipment = models.CharField("المعدة أو المكان", max_length=120)   # staff: «نقص عدد: شيف»
    staff_count = models.PositiveSmallIntegerField("العدد المطلوب", null=True, blank=True)
    staff_shift = models.CharField("الشيفت", max_length=40, blank=True)
    problem = models.TextField("المشكلة")
    interim = models.TextField("التصرف المؤقت لحد الإصلاح", blank=True)
    # the item of the report the fault affects: chosen by the quality team (or the opener, see ClaimSettings)
    item = models.ForeignKey(Item, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                             verbose_name="البند المتأثر")
    more_items = models.ManyToManyField(Item, blank=True, related_name="+", verbose_name="بنود متأثرة كمان")   # read `items`
    maint_type = models.ForeignKey(MaintenanceType, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                   verbose_name="نوع الصيانة")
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
    def is_maintenance(self):
        return self.kind == "maintenance"

    @property
    def is_staff(self):
        return self.kind == "staff"

    @property
    def icon(self):
        return self.ICONS[self.kind]

    @cached_property
    def policy(self):
        """The settings of its kind's steps."""
        return ClaimPolicy.get(self.kind)

    @property
    def with_dept(self):
        return self.state in self.WITH_DEPT

    @property
    def side(self):
        """Who it waits on or counts on, in words: «الصيانة», the department's name, or the approval."""
        if self.dept:
            return self.dept.name
        return "الصيانة" if self.is_maintenance else "الموافقة"

    @property
    def items(self):
        """Every item it affects, the first one chosen first. For a list of claims: prefetch `more_items`."""
        return ([self.item] if self.item else []) + [i for i in self.more_items.all() if i.pk != self.item_id]

    @property
    def charged_to(self):
        """Who its score counts on, in words («الفرع», a department's name), or "" before the quality team decides."""
        if self.charge == "dept":
            return self.charge_dept.name if self.charge_dept else self.side
        return "الفرع" if self.charge else ""

    @property
    def state_label(self):
        if self.state == "parts" and self.is_staff:
            return "مستني تعيين"
        return f"مستني رد {self.side}" if self.state == "new" else self.get_state_display()

    @property
    def progress(self):
        """Its steps for the line of steps: [(name, «ok» done / «now» / "")]. The approval is left out when it was skipped."""
        waiting = self.state in ("approve", "info")
        names = ["اتفتح", *(["الاعتماد"] if waiting or self.routed_at else []), "التنفيذ", "تأكيد الفرع"]
        if self.state == "rejected":
            return [("اتفتح", "ok"), ("اترفض", "now")]
        at = {"fixed": len(names) - 1, "closed": len(names)}.get(self.state, 1 if waiting else len(names) - 2)
        return [(name, "ok" if n < at else "now" if n == at else "") for n, name in enumerate(names)]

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
