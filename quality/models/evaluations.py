"""A report filled in for a branch (an «evaluation»), its lines (one per item), its photos and the history of changes
made to it."""
from decimal import Decimal

from django.conf import settings
from django.db import models, transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils import timezone

from .branches import Branch, Item, _num, range_label
from .reports import RATING_CHOICES, rtype, tone, week_start

VISIT_STATUSES = [
    ("pending", "بانتظار اعتماد مدير الجودة"),
    ("returned", "مرفوضة – تحتاج تعديل"),
    ("capa", "بانتظار الإجراء التصحيحي"),
    ("capa_ops", "بانتظار اعتماد التشغيل للإجراء"),
    ("capa_review", "بانتظار مراجعة الإجراء"),
    ("capa_returned", "الإجراء مرفوض – يحتاج تعديل"),
    ("closed", "معتمدة ومقفولة"),
]


OPEN_STATUSES = ("pending", "returned", "capa", "capa_ops", "capa_review", "capa_returned")


# a quality visit made in the night hours of «الإعدادات العامة» (at first 8 PM to 3 AM, Cairo time) is marked as a
# night visit by itself


def is_night_time(dt=None):
    """Whether `dt` (default: now) falls in the night-visit hours, in local (Cairo) time."""
    from ..general import is_night
    return is_night(timezone.localtime(dt or timezone.now()).hour)


class LiveEvaluations(models.Manager):
    """Evaluations that weren't deleted (deleted ones wait in the trash for a system admin)."""

    def get_queryset(self):
        return super().get_queryset().filter(deleted_at__isnull=True)


class Evaluation(models.Model):
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, verbose_name="الفرع")
    date = models.DateField("التاريخ")
    kind = models.CharField("التقرير", max_length=20, default="quality", db_index=True)
    week_start = models.DateField(null=True, blank=True, editable=False)   # weekly reports only
    notes = models.TextField("ملاحظات", blank=True)
    typed_notes = models.TextField(blank=True, editable=False)   # `notes` before the spelling correction (spelling/)
    # a night visit (quality visits): ticked by itself from 8 PM to 3 AM, and whoever edits the visit can change it
    night = models.BooleanField("زيارة ليلية", default=False, db_index=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, verbose_name="أدخله"
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, verbose_name="آخر تعديل",
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    # deleted = moved to the trash: hidden everywhere, a system admin can restore it or delete it for good
    deleted_at = models.DateTimeField(null=True, blank=True, db_index=True)
    deleted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    deleted_by_label = models.CharField(max_length=150, blank=True)
    # where the phone was when the report was last saved (taken on the phone, so an offline upload keeps it)
    geo_lat = models.FloatField(null=True, blank=True)
    geo_lng = models.FloatField(null=True, blank=True)
    geo_accuracy = models.FloatField(null=True, blank=True)
    geo_at = models.DateTimeField(null=True, blank=True)
    geo_distance_m = models.PositiveIntegerField(null=True, blank=True)   # from the branch, when it has a location
    # where the phone was when the form was opened (the start of the visit), kept from the first save
    start_lat = models.FloatField(null=True, blank=True)
    start_lng = models.FloatField(null=True, blank=True)
    start_accuracy = models.FloatField(null=True, blank=True)
    start_at = models.DateTimeField(null=True, blank=True)
    start_distance_m = models.PositiveIntegerField(null=True, blank=True)
    # why the phone gave no location on the last save: denied / unavailable / timeout / unsupported
    geo_error = models.CharField(max_length=16, blank=True)

    # approval and corrective action (quality visits only; see quality/workflow/). "" = not in the cycle.
    status = models.CharField("الحالة", max_length=16, choices=VISIT_STATUSES, blank=True, default="",
                              db_index=True)
    stage_at = models.DateTimeField(null=True, blank=True)      # when the current status started
    deadline = models.DateTimeField(null=True, blank=True)      # the current step's deadline (working hours)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    auto_approved = models.BooleanField(default=False)
    return_reason = models.TextField(blank=True)                # the quality manager's last rejection of the visit
    returns = models.PositiveSmallIntegerField(default=0)       # times the visit was sent back to its supervisor
    capa_rejects = models.PositiveSmallIntegerField(default=0)  # times the corrective action was sent back
    capa_submitted_at = models.DateTimeField(null=True, blank=True)
    capa_auto = models.BooleanField(default=False)              # corrective action accepted automatically
    # the branch manager (or whoever stands in) never sent it and the last deadline passed: closed with its items
    # as they are, counted as approved, and against the branch manager on the follow-up board
    capa_missed = models.BooleanField(default=False)
    closed_at = models.DateTimeField(null=True, blank=True)
    escalation = models.PositiveSmallIntegerField(default=0)    # escalation steps already sent (1, 2, 3)
    overdue_sent = models.BooleanField(default=False)           # "past the deadline" already told
    capa_reminded = models.BooleanField(default=False)          # "N hours left" sent for the current CAPA deadline

    capa_unsent_at = models.DateTimeField(null=True, blank=True)   # last told «كتبت ومابعتش» (workflow/unsent.py)

    objects = LiveEvaluations()
    all_objects = models.Manager()

    class Meta:
        verbose_name = "تقييم"
        verbose_name_plural = "التقييمات"
        ordering = ["-date", "branch__name"]
        base_manager_name = "all_objects"
        constraints = [
            # one day visit and one night visit per branch per day
            models.UniqueConstraint(fields=["branch", "date", "night"],
                                    condition=models.Q(deleted_at__isnull=True, kind="quality"),
                                    name="one_evaluation_per_branch_day_night"),
            models.UniqueConstraint(fields=["branch", "week_start"],
                                    condition=models.Q(deleted_at__isnull=True, kind="maintenance"),
                                    name="one_maintenance_per_branch_week"),
            models.UniqueConstraint(fields=["branch", "date", "created_by"],
                                    condition=models.Q(deleted_at__isnull=True, kind="visit"),
                                    name="one_visit_per_person_branch_day"),
        ]

    def __str__(self):
        return f"{self.branch} — {self.date}"

    def save(self, *args, **kwargs):
        self.week_start = week_start(self.date) if self.rtype.weekly and self.date else None
        if kwargs.get("update_fields") is not None and "date" in kwargs["update_fields"]:
            kwargs["update_fields"] = list(kwargs["update_fields"]) + ["week_start"]
        super().save(*args, **kwargs)

    @property
    def rtype(self):
        return rtype(self.kind)

    @property
    def is_maintenance(self):
        """A weekly report (the maintenance report, or any report added as weekly)."""
        return self.rtype.weekly

    @property
    def is_visit(self):
        """A report kept per person (the branch visit, or any report added that way)."""
        return self.rtype.per_person

    @property
    def kind_label(self):
        return self.rtype.name

    @property
    def what(self):
        """What to call it in a sentence: «تقييم», «تقرير صيانة», «زيارة», or the name of an added report."""
        return {"quality": "تقييم", "maintenance": "تقرير صيانة", "visit": "زيارة"}.get(self.kind, self.rtype.name)

    def clashes(self, date=None, night=None):
        """Another live report this one can't sit beside on `date` (same branch and report: same day, same week
        for a weekly report, whoever made it; same day and same person for a report kept per person; a quality
        visit: same day and both by day or both at night)."""
        date = date or self.date
        qs = Evaluation.objects.filter(branch_id=self.branch_id, kind=self.kind).exclude(pk=self.pk)
        if night is None:
            night = self.night
        if self.kind == "quality":   # a quality visit: one by day and one at night
            qs = qs.filter(night=night)
        if self.rtype.per_person:
            qs = qs.filter(created_by_id=self.created_by_id)
        if self.rtype.weekly:
            return qs.filter(week_start=week_start(date)).first()
        return qs.filter(date=date).first()

    @property
    def status_label(self):
        """The status as shown: «معتمدة تلقائياً» / «مقبول تلقائياً» when nobody reviewed it."""
        if self.status == "capa" and self.auto_approved:
            return "معتمدة تلقائياً – بانتظار الإجراء التصحيحي"
        if self.status == "closed" and self.capa_missed:
            return "اتقفلت من غير إجراء تصحيحي"
        if self.status == "closed" and self.capa_auto:
            return "مقبول تلقائياً ومقفولة"
        if self.status == "closed" and self.auto_approved and not self.capa_submitted_at:
            return "معتمدة تلقائياً ومقفولة"
        label = dict(VISIT_STATUSES).get(self.status, "")
        # maintenance reports and branch visits: whoever the settings make the approver
        return label if self.kind == "quality" else label.replace("مدير الجودة", "المعتمد")

    @property
    def approver_title(self):
        return "مدير الجودة" if self.kind == "quality" else "المعتمد"

    @property
    def locked(self):
        """Approved by the quality manager (or automatically): only an approver may still change it."""
        return self.status in ("capa", "capa_ops", "capa_review", "capa_returned", "closed")

    def totals(self):
        """(score, max score, percentage) of the branch: the items of another department (quality/owned/) aren't
        counted here, they make that department's own percentage (owned_totals)."""
        lines = [l for l in self.lines.all() if not l.department_id]
        score = sum((l.score for l in lines), Decimal("0"))
        max_total = sum((l.max_score for l in lines), Decimal("0"))
        percent = (score / max_total * 100) if max_total else Decimal("0")
        return score, max_total, percent.quantize(Decimal("0.1"))

    def owned_totals(self):
        """The percentage of each department that owns items in this report: [{"dept", "score", "max", "pct"}]."""
        from ..owned import levels
        return levels(self.lines.select_related("department"))


class EvaluationLine(models.Model):
    evaluation = models.ForeignKey(Evaluation, on_delete=models.CASCADE, related_name="lines")
    item = models.ForeignKey(Item, null=True, on_delete=models.SET_NULL)
    # snapshot so old evaluations stay correct if an item is renamed or re-weighted
    section = models.CharField(max_length=150, blank=True)
    item_name = models.CharField(max_length=500)
    max_score = models.DecimalField(max_digits=6, decimal_places=2)
    rating = models.PositiveSmallIntegerField(choices=RATING_CHOICES)
    out_of = models.PositiveSmallIntegerField(default=2)   # the top value of the item's scale
    # snapshot of the chosen option: its label, and whether it counts as a problem (note, photo, corrective action)
    label = models.CharField(max_length=60, blank=True)
    problem = models.BooleanField(default=False)
    note = models.TextField("ملاحظة", blank=True)
    typed_note = models.TextField(blank=True, editable=False)   # `note` before the spelling correction (spelling/)
    # a reading item: the number typed and the allowed range then (the rating follows from them)
    value = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    min_value = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    max_value = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    unit = models.CharField(max_length=12, blank=True)
    critical = models.BooleanField(default=False)          # the item was «حرج» when saved
    critical_sent = models.BooleanField(default=False)     # the operations manager was told about its 0
    # the department that owns the item (a copy of Item.department, kept the same when the item's department
    # changes, so old reports follow too): empty = the branch's, counted in the branch's percentage
    department = models.ForeignKey("Department", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    # «البلاغات» (quality/claims/): the supervisor confirmed that this problem was reported to maintenance before the
    # visit, so `department` is maintenance on this line only. `claimed_at`: when it was reported (kept if the claim
    # is deleted later); empty = no claim
    claim = models.ForeignKey("Claim", null=True, blank=True, on_delete=models.SET_NULL, related_name="lines")
    claimed_at = models.DateTimeField(null=True, blank=True)
    # structural work or work inside the branch, as the maintenance manager chose (quality/maint/)
    maint_type = models.ForeignKey("MaintenanceType", null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")

    class Meta:
        ordering = ["id"]

    @property
    def range_label(self):
        return range_label(self.min_value, self.max_value, self.unit)

    @property
    def value_label(self):
        return "" if self.value is None else f"{_num(self.value)}{' ' + self.unit if self.unit else ''}"

    @property
    def score(self):
        return self.max_score * self.rating / (self.out_of or 2)

    @property
    def tone(self):
        return tone(self.rating, self.out_of)


def photo_path(instance, filename):
    return f"photos/{timezone.now():%Y/%m}/{filename}"


class LinePhoto(models.Model):
    line = models.ForeignKey(EvaluationLine, on_delete=models.CASCADE, related_name="photos")
    image = models.ImageField("صورة", upload_to=photo_path, width_field="width", height_field="height")
    width = models.PositiveIntegerField(null=True, editable=False)
    height = models.PositiveIntegerField(null=True, editable=False)
    size_bytes = models.PositiveIntegerField("الحجم (بايت)", default=0)
    original_bytes = models.PositiveIntegerField("الحجم الأصلي (بايت)", default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "صورة"
        verbose_name_plural = "الصور"
        ordering = ["id"]


def erase_file(file):
    """Removes an uploaded file from the disk once the change is really saved: a save that fails and is undone keeps
    its files."""
    storage, name = file.storage, file.name
    transaction.on_commit(lambda: storage.delete(name))


@receiver(post_delete, sender=LinePhoto)
def _delete_photo_file(sender, instance, **kwargs):
    # remove the file from disk once the DB row is gone (also on cascade deletes)
    if instance.image:
        from pathlib import Path
        stem = Path(instance.image.name).stem
        erase_file(instance.image)

        def erase_thumbs():
            for thumb in (Path(settings.MEDIA_ROOT) / "thumbs").glob(f"{stem}_*.jpg"):
                thumb.unlink(missing_ok=True)
        transaction.on_commit(erase_thumbs)


class EvaluationChange(models.Model):
    """One save of an evaluation: who, when, and what changed (old -> new) per item."""

    evaluation = models.ForeignKey(Evaluation, on_delete=models.CASCADE, related_name="changes")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    user_label = models.CharField(max_length=150, blank=True)  # kept even if the user is deleted later
    at = models.DateTimeField(default=timezone.now)
    created = models.BooleanField(default=False)
    old_percent = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    new_percent = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    # list of {"kind": rating|note|photos_added|photos_removed|item_added|item_removed|notes,
    #          "section", "item", "old", "new"}
    details = models.JSONField(default=list)

    class Meta:
        verbose_name = "تعديل على تقييم"
        verbose_name_plural = "سجل التعديلات"
        ordering = ["-at", "-id"]
