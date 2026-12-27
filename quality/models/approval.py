"""Corrective actions and their photos, the list of cause types, the approval settings per report and substitutes."""
import datetime

from django.conf import settings
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils import timezone

from .departments import Department
from .evaluations import Evaluation, EvaluationLine, _delete_photo_file, photo_path


class CauseType(models.Model):
    """«نوع السبب»: what the branch manager picks as the cause of a problem (the branch itself, maintenance, a
    supplier …). A type with a department sends the item to that department to answer (causes/routing.py).
    The list is edited from «إعدادات الاعتماد › أنواع الأسباب»."""

    name = models.CharField("نوع السبب", max_length=80, unique=True)
    department = models.ForeignKey(Department, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="cause_types", verbose_name="الإدارة المسؤولة",
                                   help_text="لو اتحددت: البند بيتبعت للإدارة دي ترد عليه وتقفله.")
    help = models.CharField("شرح قصير", max_length=200, blank=True)
    active = models.BooleanField("شغّال", default=True)
    order = models.PositiveIntegerField("الترتيب", default=0)

    class Meta:
        verbose_name = "نوع سبب"
        verbose_name_plural = "أنواع الأسباب"
        ordering = ["order", "id"]

    def __str__(self):
        return self.name


class CorrectiveAction(models.Model):
    """The branch manager's corrective action for one problem (an item rated 0 or 1) of an approved quality visit,
    and the quality manager's review of it."""

    # «هترد إزاي على البند ده؟»: the three answers. An objection waiting for its reply is `dispute` below, and once it
    # is rejected the branch picks again (see `mode`)
    ANSWERS = [("", "لسه"), ("action", "إجراء تصحيحي"), ("dept", "المشكلة تبع إدارة تانية"),
               ("dispute", "اعتراض على التقييم")]
    REVIEWS = [("", "لسه"), ("accepted", "مقبول"), ("rejected", "مرفوض")]

    evaluation = models.ForeignKey(Evaluation, on_delete=models.CASCADE, related_name="actions")
    line = models.OneToOneField(EvaluationLine, on_delete=models.CASCADE, related_name="action")
    answer = models.CharField("نوع الرد", max_length=10, choices=ANSWERS, blank=True, default="")
    # «المشكلة تبع إدارة تانية»: the department the branch picked and why (it is sent there by causes/routing.py)
    picked_dept = models.ForeignKey(Department, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                    verbose_name="الإدارة المسؤولة")
    dept_reason = models.TextField("أسباب إنها تخص الإدارة", blank=True)
    cause = models.TextField("السبب", blank=True)
    immediate = models.TextField("الإجراء الفوري", blank=True)
    preventive = models.TextField("الإجراء الوقائي", blank=True)
    owner = models.CharField("المسؤول", max_length=150, blank=True)
    due = models.DateField("موعد التنفيذ", null=True, blank=True)
    review = models.CharField(max_length=10, choices=REVIEWS, blank=True, default="")
    review_note = models.TextField("سبب الرفض", blank=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    updated_at = models.DateTimeField(null=True, blank=True)
    # «اعتراض على التقييم»: instead of (or before) a corrective action the branch manager may object to the item's
    # rating; the reviewer (quality manager) accepts it, changing the rating, or rejects it with a reason
    DISPUTES = [("", "—"), ("open", "اعتراض مستني الرد"), ("accepted", "الاعتراض اتقبل"),
                ("rejected", "الاعتراض اترفض")]
    dispute = models.CharField("اعتراض على التقييم", max_length=10, choices=DISPUTES, blank=True, default="")
    dispute_reason = models.TextField("سبب الاعتراض", blank=True)
    dispute_rating = models.PositiveSmallIntegerField("التقييم المقترح", null=True, blank=True)
    dispute_old = models.PositiveSmallIntegerField("التقييم قبل الاعتراض", null=True, blank=True)
    dispute_reply = models.TextField("رد مدير الجودة", blank=True)
    dispute_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    dispute_at = models.DateTimeField(null=True, blank=True)
    dispute_decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                           on_delete=models.SET_NULL, related_name="+")
    dispute_decided_at = models.DateTimeField(null=True, blank=True)
    # «اتقفل بزيارة أحدث»: a newer visit of the same branch rated the item before this action was done, so the
    # branch isn't asked for it any more: the problem is still there (its action is asked in the newer visit), or
    # it was fixed by then
    SUPERSEDED = [("", "—"), ("recurring", "اتكررت في زيارة أحدث"), ("fixed", "اتحلت في زيارة أحدث")]
    superseded = models.CharField("اتقفل بزيارة أحدث", max_length=10, choices=SUPERSEDED, blank=True, default="")
    superseded_by = models.ForeignKey(Evaluation, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                      verbose_name="الزيارة الأحدث")
    # asked for when the problem keeps coming back after its actions (workflow/repeats.py)
    root_cause = models.TextField("السبب الجذري", blank=True)
    # sending item by item (workflow/ready_items.py): when the branch sent this item; the last deadline passed with
    # nothing (or not everything) written in it; its after-fix photo is still to come, and was asked for on its day
    sent_at = models.DateTimeField("اتبعت في", null=True, blank=True)
    unanswered = models.BooleanField("اتقفل من غير إجراء", default=False)
    photo_owed = models.BooleanField("صورة بعد التصحيح لسه مطلوبة", default=False)
    photo_asked = models.BooleanField(default=False)
    # «رفض الاعتراض» by operations (the report's «يرفض الاعتراض» box): who said the rating was right
    countered_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="+")
    # «نوع السبب» and the department the item was sent to because of it (causes/routing.py)
    cause_type = models.ForeignKey(CauseType, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                   verbose_name="نوع السبب")
    dept = models.ForeignKey(Department, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                             verbose_name="اتبعت لإدارة")
    dept_at = models.DateTimeField("اتبعت للإدارة في", null=True, blank=True)
    dept_reply = models.TextField("رد الإدارة", blank=True)
    dept_done_at = models.DateTimeField("الإدارة قفلته في", null=True, blank=True)
    dept_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                related_name="+")
    dept_late_sent = models.BooleanField(default=False)   # the «الإدارة اتأخرت» alert went out once
    # «اتنفذ فعلاً؟»: checked by the supervisor in the branch's next visit (causes/verify.py)
    VERIFY = [("", "لسه"), ("done", "اتنفذ"), ("not_done", "متنفذش")]
    verify = models.CharField("التأكد من التنفيذ", max_length=10, choices=VERIFY, blank=True, default="")
    verify_note = models.CharField("ملاحظة التأكد", max_length=300, blank=True)
    verify_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="+")
    verify_at = models.DateTimeField(null=True, blank=True)
    verify_in = models.ForeignKey(Evaluation, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                  verbose_name="اتأكد في زيارة")

    class Meta:
        verbose_name = "إجراء تصحيحي"
        verbose_name_plural = "الإجراءات التصحيحية"
        ordering = ["line_id"]

    FIELDS = ("cause", "immediate", "preventive", "owner", "due")
    # what `missing` calls the others when they are empty (the FIELDS go by their own names)
    LACKS = {"cause_type": "نوع السبب", "photo": "صورة بعد التصحيح", "dept": "الإدارة المسؤولة",
             "dept_reason": "أسباب إنها تخص الإدارة"}

    @property
    def mode(self):
        """How this item is answered now: «dispute», «dept», «action», or "" when nothing was picked yet."""
        if self.dispute == "open":
            return "dispute"
        if self.answer in ("action", "dept"):
            return self.answer
        # actions written before the three answers existed have no `answer`
        written = self.cause or self.immediate or self.preventive or self.cause_type_id or self.fix_photos
        return "action" if written else ""

    @property
    def settled(self):
        """Nothing is asked of the branch for this item any more: a newer visit settled it, its time ran out, or an
        accepted objection took it out of the problems."""
        return bool(self.superseded or self.unanswered or (self.dispute == "accepted" and not self.line.problem))

    @property
    def fix_photos(self):
        """«دليل التنفيذ»: the photos after the fix."""
        return [p for p in self.photos.all() if not p.for_dispute]

    @property
    def dispute_photos(self):
        """The photos that support the objection."""
        return [p for p in self.photos.all() if p.for_dispute]

    def drop_unused(self):
        """Empties what was written under an answer the branch didn't send in the end (called on sending)."""
        if self.mode == "dept":
            self.cause, self.immediate, self.preventive, self.cause_type = "", "", "", None
            self.root_cause = ""
        elif self.mode == "action":
            self.picked_dept, self.dept_reason = None, ""

    def missing(self, need_photo=False, need_type=False, to_dept=False):
        """Labels of what is still empty (and the after-fix photo, when the settings require it, and the cause type
        when the list is on). Nothing while the item's rating is disputed, once a dispute took it out of the
        problems, or once a newer visit settled it. An item that goes to a department (`to_dept`, or already sent)
        doesn't need a preventive action from the branch: the department answers it."""
        if self.settled or self.dispute == "open":
            return []
        if self.mode == "dept":
            return ([] if self.picked_dept_id else [self.LACKS["dept"]]) + (
                [] if self.dept_reason else [self.LACKS["dept_reason"]])
        fields = [f for f in self.FIELDS if not (f == "preventive" and (to_dept or self.dept_id))]
        out = [self._meta.get_field(f).verbose_name for f in fields if not getattr(self, f)]
        if need_type and not self.cause_type_id:
            out.insert(0, self.LACKS["cause_type"])
        if need_photo and not self.fix_photos:
            out.append(self.LACKS["photo"])
        return out

    def superseded_text(self):
        """«المشكلة اتكررت في زيارة يوم …» / «اتحلت في زيارة يوم …» (empty when a newer visit didn't settle it)."""
        if not self.superseded:
            return ""
        day = f"\u2066{self.superseded_by.date:%Y-%m-%d}\u2069" if self.superseded_by else "أحدث"
        if self.superseded == "recurring":
            return f"المشكلة اتكررت في زيارة يوم {day} — الإجراء التصحيحي مطلوب في الزيارة الجديدة"
        return f"المشكلة اتحلت في زيارة يوم {day}"


class ActionPhoto(models.Model):
    """«دليل التنفيذ»: a photo of the place after the fix, or a photo that supports an objection (`for_dispute`)."""

    action = models.ForeignKey(CorrectiveAction, on_delete=models.CASCADE, related_name="photos")
    for_dispute = models.BooleanField("صورة مع الاعتراض", default=False)
    image = models.ImageField("صورة", upload_to=photo_path, width_field="width", height_field="height")
    width = models.PositiveIntegerField(null=True, editable=False)
    height = models.PositiveIntegerField(null=True, editable=False)
    size_bytes = models.PositiveIntegerField(default=0)
    # the phone's own name for it: a photo sent again, because the answer didn't arrive, is known by it (capa_photo_add)
    uid = models.CharField(max_length=32, blank=True, default="", editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]


@receiver(post_delete, sender=ActionPhoto)
def _delete_action_photo_file(sender, instance, **kwargs):
    _delete_photo_file(sender, instance)


class ApprovalPolicy(models.Model):
    """The approval procedure's settings, one row per report kind, changed from «إعدادات الاعتماد» in the app:
    whether the report goes through approval, which stages are on, each stage's deadline, automatic approval,
    who acts, who is told and when to escalate."""

    kind = models.CharField("التقرير", max_length=20, default="quality", unique=True)
    enabled = models.BooleanField("التقرير ده بيمر على الاعتماد", default=True,
                                  help_text="لو اتقفل: التقرير بيتحفظ على طول من غير اعتماد ولا إجراء تصحيحي")

    visit_approval = models.BooleanField("اعتماد الزيارة من مدير الجودة", default=True,
                                         help_text="لو اتقفل: الزيارة بتروح لمدير الفرع على طول بعد الحفظ")
    capa = models.BooleanField("الإجراء التصحيحي من مدير الفرع", default=True,
                               help_text="لو اتقفل: الزيارة بتتقفل بعد اعتمادها")
    capa_review = models.BooleanField("مراجعة الإجراء التصحيحي من مدير الجودة", default=True,
                                      help_text="لو اتقفل: الزيارة بتتقفل أول ما مدير الفرع يبعت الإجراء")
    require_photo = models.BooleanField("صورة إجبارية على أي بند 0 أو 1", default=True)
    capa_photo = models.BooleanField("صورة إجبارية بعد التصحيح في الإجراء التصحيحي", default=False)
    # sending item by item (workflow/ready_items.py)
    send_ready = models.BooleanField(
        "كل بند خلص يتبعت لوحده", default=True,
        help_text="«إرسال» بيبعت البنود الجاهزة ويسيب الناقصة. ولو المدة النهائية خلصت، الجاهز بيروح للمراجعة والناقص "
                  "بس هو اللي يتقفل من غير إجراء. لو اتقفل: لازم كل البنود تخلص الأول.")
    photo_later_days = models.PositiveSmallIntegerField(
        "الصورة تستنى معاد التصليح لحد (يوم)", default=30,
        help_text="لو موعد التنفيذ لسه جاي وفي خلال المدة دي: البند يتبعت من غير صورة، والبرنامج يطلبها يوم الموعد. "
                  "0 = الصورة مطلوبة مع الإرسال دايماً.")
    # how the corrective-action page looks for whoever writes it
    capa_steps = models.BooleanField(
        "الإجراء التصحيحي بند بند", default=True,
        help_text="قائمة بالبنود وحالة كل واحد، وكل بند بيتفتح لوحده ويتحفظ لوحده، والصور بتترفع أول ما تتصور. "
                  "لو اتقفل: كل البنود في صفحة واحدة وبتتبعت مرة واحدة.")
    capa_shared = models.BooleanField(
        "المسؤول والموعد مرة واحدة لكل البنود", default=True,
        help_text="بيتكتبوا مرة واحدة فوق ويتحطوا في كل البنود، ويتغيّروا لبند لوحده من جوه البند.")
    approve_hours = models.PositiveSmallIntegerField("مدة اعتماد الزيارة (مدير الجودة)", default=12)
    auto_approve = models.BooleanField("اعتماد تلقائي لو المدة خلصت", default=True)
    fix_hours = models.PositiveSmallIntegerField("مدة تعديل الزيارة المرفوضة (المشرف)", default=12)
    capa_hours = models.PositiveSmallIntegerField("مدة كتابة الإجراء التصحيحي (مدير الفرع)", default=24)
    review_hours = models.PositiveSmallIntegerField("مدة مراجعة الإجراء (مدير الجودة)", default=12)
    auto_accept = models.BooleanField("قبول تلقائي للإجراء لو المدة خلصت", default=True)
    capa_fix_hours = models.PositiveSmallIntegerField("مدة تعديل الإجراء المرفوض (مدير الفرع)", default=24)
    capa_remind_hours = models.PositiveSmallIntegerField(
        "تذكير مدير الفرع قبل ما مدة الإجراء تخلص بـ (ساعة)", default=4,
        help_text="تنبيه على الموبايل مرة واحدة قبل الميعاد. 0 = من غير تذكير.")
    capa_close_hours = models.PositiveSmallIntegerField(
        "قفل الزيارة لو مفيش إجراء تصحيحي بعد (ساعة)", default=0,
        help_text="من اعتماد الزيارة (أو من رفض الإجراء). لو مدير الفرع ولا اللي بينوب عنه بعت الإجراء، الزيارة "
                  "بتتقفل بالبنود زي ما هي وتتحسب معتمدة، وده بيتسجل على مدير الفرع. 0 = مش بتتقفل.")
    ops_review = models.BooleanField("اعتماد الإجراء التصحيحي من التشغيل قبل المعتمد", default=False,
                                     help_text="لو اتشغّل: الإجراء بيروح للتشغيل الأول، ولما يعتمده يروح للمعتمد")
    ops_hours = models.PositiveSmallIntegerField("مدة اعتماد التشغيل للإجراء", default=24)
    ops_auto_pass = models.BooleanField("لو مدة التشغيل خلصت الإجراء يعدّي للمعتمد", default=True,
                                        help_text="لو اتقفل: بيستنى التشغيل، وبيوصلهم تنبيه «المدة خلصت»")
    ops_reviewers = models.JSONField(default=list, blank=True)   # audience codes; empty = the operations manager
    step_in = models.BooleanField("المدير اللي فوق يقدر يخلّص خطوة اللي تحته", default=True,
                                  help_text="مثلاً مدير التشغيل يكتب الإجراء التصحيحي لو مدير الفرع مش موجود")
    sector_rejects = models.PositiveSmallIntegerField("تصعيد لو الإجراء اترفض", default=2,
                                                      help_text="عدد مرات الرفض (0 = من غير)")
    # who approves and who writes the corrective action: the report's «يعتمد» / «إجراء تصحيحي» permissions
    # who gets a copy of an alert is chosen for all the reports in the alert's settings; here, only what is different
    # for this report: {alert code: [who]} (workflow/report_copies.py)
    routes = models.JSONField(default=dict, blank=True)
    # escalation while the corrective action isn't in: [{"hours": 24, "to": [audience]}], counted from approval
    escalations = models.JSONField(default=list, blank=True)
    working_days = models.BooleanField("الساعات أيام العمل بس (من غير الجمعة والسبت)", default=True)
    # «نوع السبب» and sending items to the department responsible for the cause (causes/)
    cause_types = models.BooleanField("نوع السبب من قائمة في كل بند", default=True,
                                      help_text="مدير الفرع بيختار نوع السبب (الفرع، صيانة، مورد…) من «أنواع الأسباب».")
    dept_routing = models.BooleanField(
        "البند يتبعت للإدارة المسؤولة عن السبب", default=True,
        help_text="لو نوع السبب ليه إدارة: البند بيتبعت لها ترد عليه، ومدير الفرع مش مطلوب منه إجراء وقائي فيه.")
    dept_hours = models.PositiveSmallIntegerField("مدة رد الإدارة على البند (ساعة)", default=48)
    # «المشكلة تبع إدارة تانية»: the branch picks the department itself (causes/common.py, causes/routing.py)
    dept_choice = models.BooleanField(
        "الفرع يقدر يختار إدارة تانية مسؤولة عن المشكلة", default=True,
        help_text="بيختار الإدارة ويكتب الأسباب بدل الإجراء التصحيحي. لو اتقفل: يكتب إجراء أو يعترض بس.")
    dept_after_review = models.BooleanField(
        "البند يوصل للإدارة بعد قبول المراجعة", default=True,
        help_text="لو اتقفل: بيوصل للإدارة أول ما الفرع يبعت الرد، من غير ما يستنى المراجعة.")
    choice_depts = models.JSONField(default=list, blank=True)   # department ids to pick from; empty = all active ones
    # items another department answers for (Item.department, e.g. delivery): quality/owned/
    owned_route = models.BooleanField(
        "بنود الإدارات تروح لإدارتها بعد الاعتماد", default=True,
        help_text="البند اللي ليه «إدارة مسؤولة» في «الفروع والبنود»: لو فيه مشكلة بيروح للإدارة دي تكتب الإجراء "
                  "التصحيحي، ومدير الفرع مش مطلوب منه إجراء عليه. لو اتقفل: مدير الفرع بيكتب الإجراء زي أي بند.")
    owned_review = models.BooleanField("مدير الجودة يراجع رد الإدارة", default=True,
                                       help_text="لو اتقفل: رد الإدارة بيتقبل أول ما تبعته.")
    # checking in the next visit that the action was really done (causes/verify.py)
    verify = models.BooleanField("التأكد من تنفيذ الإجراءات في الزيارة اللي بعدها", default=True,
                                 help_text="المشرف في الزيارة الجديدة بيعلّم على إجراءات الزيارات اللي فاتت: اتنفذ "
                                           "ولا لأ.")
    effect_days = models.PositiveSmallIntegerField(
        "فعالية الإجراء: المشكلة رجعت خلال (يوم)", default=60,
        help_text="لو البند بقى خطأ تاني في زيارة خلال المدة دي بعد ما الإجراء اتقبل، يتحسب إن الإجراء مانفعش.")
    # written and never sent (workflow/unsent.py)
    capa_unsent_hours = models.PositiveSmallIntegerField(
        "تنبيه «كتبت ومابعتش» بعد", default=2,
        help_text="لو مدير الفرع كتب في الإجراء ووقف من غير ما يبعت. بيتكرر بس لو كتب حاجة جديدة ووقف تاني. 0 = من غير تنبيه.")
    # a problem that keeps coming back (workflow/repeats.py)
    root_after = models.PositiveSmallIntegerField(
        "السبب الجذري مطلوب لو المشكلة رجعت بعد", default=2,
        help_text="عدد الإجراءات اللي اتبعتت قبل كده على نفس البند في الفرع ومانفعتش (في خلال مدة «المشكلة تتحسب رجعت»). "
                  "وساعتها الإجراء الوقائي لازم يختلف عنهم كلهم. 0 = مش مطلوب.")
    # a branch that keeps not answering (causes/habit.py)
    habit_count = models.PositiveSmallIntegerField(
        "تصعيد لو الفرع قفل من غير إجراء (مرة)", default=3,
        help_text="لو الفرع قفل العدد ده من الزيارات من غير إجراء تصحيحي في المدة اللي تحت. 0 = من غير.")
    habit_days = models.PositiveSmallIntegerField("في آخر (يوم)", default=30)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")

    class Meta:
        verbose_name = "إعدادات الاعتماد"
        verbose_name_plural = "إعدادات الاعتماد"

    HOURS = ("approve_hours", "fix_hours", "capa_hours", "review_hours", "capa_fix_hours", "ops_hours", "dept_hours")

    DEFAULT_ESCALATIONS = [{"hours": 24, "to": ["branch_managers", "ops"]}, {"hours": 48, "to": ["ops"]},
                           {"hours": 72, "to": ["sector"]}]

    @classmethod
    def get(cls, kind="quality"):
        # quality visits go through approval by default; maintenance reports and branch visits once switched on
        # (get_or_create: of two people asking at the first moment, one makes the row and the other reads it)
        return cls.objects.get_or_create(kind=kind, defaults={"enabled": kind == "quality"})[0]

    def save(self, *args, **kwargs):
        if self._state.adding and not self.escalations:
            self.escalations = [dict(s) for s in self.DEFAULT_ESCALATIONS]
        super().save(*args, **kwargs)

    def asks_photo(self, action):
        """Whether `action` can't be sent without its after-fix photo now: the photo is required, and its fix date is
        not a coming day the photo may wait for."""
        if not self.capa_photo or action.photo_owed:
            return False
        today = timezone.localdate()
        last = today + datetime.timedelta(days=self.photo_later_days)
        return not (action.due and today < action.due <= last)

    def steps(self):
        return sorted(self.escalations or [], key=lambda s: s["hours"])

    def steps_after_close(self):
        """The escalation steps that come too late: with no corrective action the report closes by itself first
        (`capa_close_hours`; at the same hour the closing wins), so nobody would get them."""
        if not self.capa or not self.capa_close_hours:
            return []
        return [st for st in self.steps() if st["hours"] >= self.capa_close_hours]


class Delegation(models.Model):
    """«البديل»: someone stands in for an absent person in the approval steps between two dates (both included)."""

    absent = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="delegations",
                               verbose_name="الغايب")
    substitute = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="acting_for",
                                   verbose_name="البديل")
    start = models.DateField("من")
    end = models.DateField("لحد")
    note = models.CharField("ملاحظة", max_length=150, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-start"]
        verbose_name = "بديل"
        verbose_name_plural = "البدلاء"

    def __str__(self):
        return f"{self.substitute} بدل {self.absent} ({self.start} → {self.end})"
