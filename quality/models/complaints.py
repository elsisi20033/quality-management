"""Customer complaints: the lists kept in «إعدادات الشكاوى» (channels, actions, responsibles, problem types
and their causes; the departments are the company's own: departments.py), the complaints themselves, their photos and videos."""
import uuid

from django.conf import settings
from django.db import models
from django.db.models.signals import post_delete
from django.utils import timezone

from .branches import Branch
from .departments import Department
from .evaluations import _delete_photo_file, erase_file
from .general import _num

# ── شكاوى العملاء ────────────────────────────────────────────────────────────────────────────────────────────
# Every list on the complaint screen is kept in «الإعدادات › إعدادات الشكاوى». A complaint keeps the names as they
# were when it was saved, so renaming or stopping one later doesn't change old complaints; a choice in use is
# stopped (active=False), not deleted.

COMPLAINT_OPTION_KINDS = [
    ("channel", "طرق الطلب"), ("action", "الإجراء المتخذ"), ("reply", "رد العميل"), ("comp", "أنواع التعويض"),
    ("final", "الحالة النهائية"), ("feedback", "نتيجة الفيد باك"), ("safety", "إجراء مشرف الجودة (سلامة غذاء)"),
    ("root", "السبب الجذري"),
]
# what the yes/no box of each kind means (blank = no box)
COMPLAINT_OPTION_FLAGS = {"reply": "يلزم تعويض", "comp": "ليه تكلفة", "channel": "الافتراضي"}


# who pays a complaint's compensation: the cost centre of the department responsible (the default), a branch (chosen
# after the complaint was sent), the delivery employee himself (not counted in the compensation paid), or customer
# satisfaction (a complaint that couldn't be verified)
CHARGE_CHOICES = [("dept", "مركز تكلفة الإدارة المسؤولة"), ("branch", "الفرع"),
                  ("driver", "موظف الدليفري"), ("agent", "موظف الكول سنتر"), ("care", "إرضاء العملاء")]
EMPLOYEE_PAYERS = ("driver", "agent")   # they pay it themselves: not counted in what the company paid
CARE_CENTRE = "إرضاء العملاء"
VERIFIED_CHOICES = [("yes", "أيوه، اتأكدت"), ("no", "لأ، مش قادرين نتأكد")]
# the name an unverified complaint is shown with
UNVERIFIED_LABEL = "ترضية عميل — شكوى غير مؤكدة"
# what the call centre reads with a food-safety type, until it is changed on the type in «إعدادات الشكاوى»
SAFETY_STAFF_NOTE = "سلامة غذاء: لازم توضّح للعميل إن المنتج ده لازم يرجع تاني."


class ComplaintOption(models.Model):
    """One choice of a simple complaint list: an order channel, an action, a customer reply, a compensation type, a
    final status or a feedback result. `flag`: «يلزم تعويض» on a reply, «ليه تكلفة» on a compensation type.
    `needs_order_no` (order channels only): a complaint about an order that came this way needs its order number."""

    kind = models.CharField("القايمة", max_length=10, choices=COMPLAINT_OPTION_KINDS)
    name = models.CharField("الاسم", max_length=100)
    flag = models.BooleanField(default=False)
    needs_order_no = models.BooleanField("رقم الأوردر مطلوب", default=False)
    active = models.BooleanField("نشط", default=True)
    order = models.PositiveIntegerField("الترتيب", default=0)

    class Meta:
        verbose_name = "اختيار في الشكاوى"
        verbose_name_plural = "اختيارات الشكاوى"
        ordering = ["order", "id"]
        constraints = [models.UniqueConstraint(fields=["kind", "name"], name="one_complaint_option_per_kind")]

    def __str__(self):
        return self.name


class ComplaintResponsible(models.Model):
    """Who the complaint is on (الفرع - تجهيز، الطيار...), the department it goes to, and whether the driver's name
    is asked for."""

    name = models.CharField("المسؤول", max_length=100, unique=True)
    department = models.ForeignKey(Department, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="responsibles", verbose_name="الإدارة")
    asks_driver = models.BooleanField("يطلب اسم المندوب", default=False)
    # a complaint on it may be charged to a call-centre employee (complaints/agent_charge.py)
    asks_agent = models.BooleanField("يتحمّل على موظف كول سنتر", default=False)
    active = models.BooleanField("نشط", default=True)
    order = models.PositiveIntegerField("الترتيب", default=0)

    class Meta:
        verbose_name = "مسؤول (شكاوى)"
        verbose_name_plural = "المسؤولين (شكاوى)"
        ordering = ["order", "id"]

    def __str__(self):
        return self.name


class ComplaintType(models.Model):
    """A kind of problem (نقص عدد، جودة...): its causes, the responsibles that may be chosen with it, and whether it
    asks the branch, or the departments it is put on, for a corrective action (سلامة الغذاء)."""

    name = models.CharField("نوع المشكلة", max_length=100, unique=True)
    opens_capa = models.BooleanField("يطلب إجراء تصحيحي من الفرع", default=False)
    # off: the department the responsibility is put on is only told of it (complaints/responsibility.py)
    asks_dept_action = models.BooleanField("يطلب إجراء تصحيحي من الإدارة المسؤولة", default=False)
    # سلامة الغذاء: every quality supervisor hears of it; one of them takes it and says whether the problem is still there
    safety_pool = models.BooleanField("يروح لمشرفين الجودة (سلامة غذاء)", default=False)
    responsibles = models.ManyToManyField(ComplaintResponsible, blank=True, related_name="types",
                                          verbose_name="المسؤولين المسموح بيهم")
    # shown to the call centre with every complaint of this type (empty = nothing shown)
    staff_note = models.TextField("ملاحظة للكول سنتر", blank=True)
    # how many causes / responsibles one complaint of this type may have (1 = only the main one)
    max_causes = models.PositiveSmallIntegerField("أقصى عدد أسباب في الشكوى", default=3)
    max_responsibles = models.PositiveSmallIntegerField("أقصى عدد متسببين في الشكوى", default=3)
    # the quality items a complaint of this type is about: the branch's next visit marks them (complaints/visits.py)
    items = models.ManyToManyField("quality.Item", blank=True, related_name="complaint_types",
                                   verbose_name="بنود الجودة المرتبطة")
    needs_root = models.BooleanField("السبب الجذري مطلوب", default=False)
    active = models.BooleanField("نشط", default=True)
    order = models.PositiveIntegerField("الترتيب", default=0)

    class Meta:
        verbose_name = "نوع مشكلة"
        verbose_name_plural = "أنواع المشاكل"
        ordering = ["order", "id"]

    def __str__(self):
        return self.name


class ComplaintCause(models.Model):
    """A cause of a problem type, and who is usually responsible for it (chosen on its own on the form)."""

    type = models.ForeignKey(ComplaintType, on_delete=models.CASCADE, related_name="causes",
                             verbose_name="نوع المشكلة")
    name = models.CharField("السبب الأولي", max_length=100)
    responsible = models.ForeignKey(ComplaintResponsible, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+", verbose_name="المسؤول الافتراضي")
    active = models.BooleanField("نشط", default=True)
    order = models.PositiveIntegerField("الترتيب", default=0)

    class Meta:
        verbose_name = "سبب أولي"
        verbose_name_plural = "الأسباب الأولية"
        ordering = ["order", "id"]
        constraints = [models.UniqueConstraint(fields=["type", "name"], name="one_cause_name_per_type")]

    def __str__(self):
        return self.name


class Complaint(models.Model):
    """A customer complaint about a branch, as the call centre takes it; then the customer-care follow-up call (the
    department's review — final status and operations rating — is kept for older complaints, not asked any more), and, for a type that asks for it, the branch's
    corrective action."""

    date = models.DateField("التاريخ", db_index=True)
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="complaints", verbose_name="الفرع")
    phone = models.CharField("رقم العميل", max_length=20, db_index=True)
    customer = models.CharField("اسم العميل", max_length=120, blank=True)
    channel = models.CharField("طريقة الطلب", max_length=100)
    order_no = models.CharField("رقم الأوردر", max_length=50, blank=True)
    order_time = models.TimeField("وقت تنفيذ الطلب", null=True, blank=True)
    complaint_time = models.TimeField("وقت تلقي الشكوى", null=True, blank=True)
    type = models.CharField("نوع المشكلة", max_length=100, db_index=True)
    cause = models.CharField("السبب الأولي", max_length=100)
    responsible = models.CharField("المسؤول", max_length=100)
    # more causes / responsibles beside the main ones above (names, as saved). The main responsible decides the
    # department (and its cost centre); the others' departments are told too.
    extra_causes = models.JSONField("أسباب تانية", default=list, blank=True)
    extra_responsibles = models.JSONField("متسببين تانيين", default=list, blank=True)
    department = models.CharField("الإدارة المسؤولة", max_length=100, blank=True)
    department_ref = models.ForeignKey(Department, null=True, blank=True, on_delete=models.SET_NULL,
                                       related_name="complaints")
    driver = models.CharField("اسم المندوب", max_length=120, blank=True)
    details = models.TextField("تفاصيل الشكوى")
    # what the person typed before a spelling correction they accepted: {field: text} (quality/spelling/)
    typed = models.JSONField("النص قبل التصحيح", default=dict, blank=True, editable=False)
    action = models.CharField("الإجراء المتخذ", max_length=100)
    reply = models.CharField("رد العميل", max_length=100)
    compensated = models.BooleanField("تم تعويض العميل", default=False)
    comp_type = models.CharField("نوع التعويض", max_length=100, blank=True)
    comp_cost = models.DecimalField("تكلفة التعويض", max_digits=10, decimal_places=2, default=0)
    documented = models.BooleanField("شكوى موثقة", default=False)
    notes = models.TextField("ملاحظات إضافية", blank=True)
    # the department's review
    final_status = models.CharField("الحالة النهائية", max_length=100, blank=True)
    ops_rating = models.CharField("تقييم التشغيل", max_length=100, blank=True)
    review_note = models.TextField("ملاحظة المراجعة", blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    # customer care's follow-up call
    feedback = models.CharField("الفيد باك", max_length=100, blank=True)
    feedback_note = models.TextField("ملاحظة الفيد باك", blank=True)
    feedback_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")
    feedback_at = models.DateTimeField(null=True, blank=True)
    # the branch's corrective action (types that ask for one)
    capa_required = models.BooleanField("مطلوب إجراء تصحيحي", default=False)
    capa_cause = models.TextField("سبب المشكلة (من الفرع)", blank=True)
    capa_action = models.TextField("الإجراء التصحيحي", blank=True)
    capa_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                related_name="+")
    capa_at = models.DateTimeField(null=True, blank=True)
    # the departments it is put on owe a corrective action (from its type, when recorded). Off: what they were asked or
    # wrote before stays in the database, but isn't waited for or shown
    dept_action_required = models.BooleanField("مطلوب إجراء من الإدارة المسؤولة", default=False)
    # the root cause, found after looking into it («complaint_cause.edit»: complaints/responsibility.py)
    root_required = models.BooleanField("السبب الجذري مطلوب", default=False)   # from its type, when recorded
    root_cause = models.CharField("السبب الجذري", max_length=100, blank=True)
    root_note = models.TextField("شرح السبب الجذري", blank=True)
    root_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                related_name="+")
    root_at = models.DateTimeField(null=True, blank=True)
    # who pays the compensation (can change after the complaint is sent; «complaint_charge.edit»)
    warning = models.BooleanField("الشكوى تنبيه", default=False)
    verified = models.CharField("الشكوى اتأكدت؟", max_length=3, blank=True, choices=VERIFIED_CHOICES)
    charge_to = models.CharField("التعويض يتحمّل على", max_length=10, default="dept", choices=CHARGE_CHOICES)
    charge_branch = models.CharField("الفرع اللي اتحمّل التعويض", max_length=120, blank=True)
    charge_driver = models.CharField("موظف الدليفري اللي اتحمّل التعويض", max_length=120, blank=True)
    charge_agent = models.CharField("موظف الكول سنتر اللي اتحمّل التعويض", max_length=120, blank=True)
    charge_agent_code = models.CharField("كود موظف الكول سنتر", max_length=30, blank=True)
    charge_reason = models.CharField("سبب التحميل", max_length=200, blank=True)
    charge_asked_by = models.CharField("مين طلب التحميل", max_length=120, blank=True)
    charge_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="+")
    charge_at = models.DateTimeField(null=True, blank=True)
    # سلامة الغذاء: the quality supervisor who took it, what they did, and whether the problem is still there
    safety = models.BooleanField("سلامة غذاء (لمشرفين الجودة)", default=False, db_index=True)
    safety_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="+")
    safety_taken_at = models.DateTimeField(null=True, blank=True)
    safety_action = models.CharField("إجراء مشرف الجودة", max_length=100, blank=True)
    safety_open = models.BooleanField("المشكلة قائمة", null=True, blank=True)
    safety_note = models.TextField("ملاحظات مشرف الجودة", blank=True)
    safety_at = models.DateTimeField(null=True, blank=True)
    client_id = models.CharField(max_length=64, blank=True, default="", db_index=True)   # saved offline: no doubles
    imported = models.BooleanField("منقولة من الشيت", default=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "شكوى عميل"
        verbose_name_plural = "شكاوى العملاء"
        ordering = ["-date", "-id"]

    def __str__(self):
        return f"شكوى {self.pk} — {self.branch} — {self.date}"

    @property
    def stage(self):
        """Where the complaint stands: (key, label)."""
        if self.safety and self.safety_open is None:
            return "safety", "مستنية مشرف الجودة"
        if self.capa_required and not self.capa_action:
            return "capa", "مستنية إجراء الفرع"
        if not self.feedback:
            return "feedback", "مستنية الفيد باك"
        if self.waiting_departments:   # last: the customer's call doesn't wait for the departments
            return "dept", "مستنية إجراء الإدارة"
        if self.waiting_root:
            return "root", "مستنية السبب الجذري"
        return "done", "خلصت"

    @property
    def waiting_departments(self):
        """The departments that were asked about it and haven't written their corrective action."""
        if not self.dept_action_required:
            return []
        return [a.department for a in self.dept_actions.all() if not a.action]

    @property
    def waiting_root(self):
        """Its type asks for the root cause and nobody wrote it (not asked for a complaint nobody could verify)."""
        return self.root_required and not self.unverified and not (self.root_cause or self.root_note)

    @property
    def all_causes(self):
        """The main cause, then the others."""
        return [self.cause, *(self.extra_causes or [])]

    @property
    def all_responsibles(self):
        """The main responsible, then the others."""
        return [self.responsible, *(self.extra_responsibles or [])]

    @property
    def causes_text(self):
        return "، ".join(x for x in self.all_causes if x)

    @property
    def responsibles_text(self):
        return "، ".join(x for x in self.all_responsibles if x)

    @property
    def unverified(self):
        return self.verified == "no"

    @property
    def charge_label(self):
        """Who pays: «مركز تكلفة التشغيل», «الفرع: …», «موظف الدليفري: …», «موظف الكول سنتر: …» or «إرضاء العملاء»."""
        if self.charge_to == "driver":
            return f"موظف الدليفري: {self.charge_driver}"
        if self.charge_to == "agent":
            code = f" (كود \u2068{self.charge_agent_code}\u2069)" if self.charge_agent_code else ""
            return f"موظف الكول سنتر: {self.charge_agent}{code}"
        if self.charge_to == "branch":
            return f"الفرع: {self.charge_branch}" if self.charge_branch else "الفرع"
        if self.charge_to == "care":
            return CARE_CENTRE
        return f"مركز تكلفة {self.department}" if self.department else "مركز تكلفة الإدارة المسؤولة"

    def settle_charge(self):
        """«إرضاء العملاء» as the department responsible and «مش قادرين نتأكد منها» mean the same: one choice, «care»."""
        if self.charge_to == "dept" and self.department == CARE_CENTRE:
            self.charge_to, self.verified = "care", "no"

    def refresh_documented(self):
        """«موثقة» = it has a photo or a video. A complaint brought from the sheet keeps what it had."""
        documented = self.photos.exists() or self.videos.exists() or (self.imported and self.documented)
        if documented != self.documented:
            self.documented = documented
            self.save(update_fields=["documented"])


def company_paid():
    """The compensation the company paid, to add up in a query: without what an employee pays himself."""
    return models.Sum("comp_cost", filter=~models.Q(charge_to__in=EMPLOYEE_PAYERS))


# «تحليل الوقت والتاريخ» on the complaints dashboard counts by one of these two times
COMPLAINT_TIME_CHOICES = [("order", "وقت تنفيذ الطلب"), ("complaint", "وقت تلقي الشكوى")]
# the day must divide evenly into the parts
COMPLAINT_BAND_CHOICES = [(1, "ساعة"), (2, "ساعتين"), (3, "3 ساعات"), (4, "4 ساعات"), (6, "6 ساعات"), (12, "12 ساعة")]


class ComplaintTimeSettings(models.Model):
    """«إعدادات الشكاوى › تحليل الوقت» (one row): how the complaints dashboard cuts the day and the period
    (complaints/by_time.py)."""

    basis = models.CharField("التحليل يبدأ بـ", max_length=10, default="order", choices=COMPLAINT_TIME_CHOICES)
    day_start = _num("اليوم بيبدأ من الساعة", 6, 0, 23)
    band_hours = models.PositiveIntegerField("طول كل فترة في اليوم", default=3, choices=COMPLAINT_BAND_CHOICES)
    daily_up_to = _num("التاريخ يوم بيوم لحد (يوم)", 31, 1, 100)
    # the complaints list's «المتكرر» filter starts with this number (complaints/filters.py)
    repeat_times = _num("المتكرر: كام مرة على الأقل", 2, 2, 50)

    class Meta:
        verbose_name = "إعدادات تحليل وقت الشكاوى"
        verbose_name_plural = "إعدادات تحليل وقت الشكاوى"

    def __str__(self):
        return "تحليل وقت الشكاوى"

    @classmethod
    def get(cls):
        return cls.objects.order_by("pk").first() or cls.objects.create()


class ComplaintEvent(models.Model):
    """One line of a complaint's log: who did what after it was sent (charging, verifying, the food-safety follow-up)."""

    complaint = models.ForeignKey(Complaint, on_delete=models.CASCADE, related_name="events")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                             related_name="+")
    text = models.CharField(max_length=300)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-at", "-id"]


def complaint_photo_path(instance, filename):
    return f"complaints/{timezone.now():%Y/%m}/{filename}"


class ComplaintPhoto(models.Model):
    complaint = models.ForeignKey(Complaint, on_delete=models.CASCADE, related_name="photos")
    image = models.ImageField("صورة", upload_to=complaint_photo_path, width_field="width", height_field="height")
    width = models.PositiveIntegerField(null=True, editable=False)
    height = models.PositiveIntegerField(null=True, editable=False)
    size_bytes = models.PositiveIntegerField(default=0)
    original_bytes = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]


post_delete.connect(_delete_photo_file, sender=ComplaintPhoto)



def complaint_video_path(instance, filename):
    # our own name (never the uploaded one) with the extension the check found: see complaints/videos.py
    return f"complaints/videos/{timezone.now():%Y/%m}/{uuid.uuid4().hex}.{instance.kind}"


class ComplaintVideo(models.Model):
    """A video of a complaint, kept as it was recorded (no shrinking). Allowed kinds, size and count:
    «الإعدادات العامة › الصور والفيديو»."""
    complaint = models.ForeignKey(Complaint, on_delete=models.CASCADE, related_name="videos")
    file = models.FileField("فيديو", upload_to=complaint_video_path)
    kind = models.CharField(max_length=10)   # mp4 / mov / webm …
    size_bytes = models.PositiveBigIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]

    @property
    def size_mb(self):
        return round(self.size_bytes / 1024 / 1024, 1)


def _delete_video_file(sender, instance, **kwargs):
    # the file goes when the row goes (also when the whole complaint is deleted)
    if instance.file:
        erase_file(instance.file)


post_delete.connect(_delete_video_file, sender=ComplaintVideo)
