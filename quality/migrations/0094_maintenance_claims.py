"""«البلاغات»: the faults a branch reports to maintenance, their settings, the starting choices of urgency and the
permissions. «يشوف» starts with whoever opens the quality or maintenance report, «يعدّل» (open a claim, confirm the
repair) with whoever writes the branch's corrective action on a quality visit, and the settings with whoever changes the
approval's. Nobody gets «شغل الصيانة على البلاغات»: it is ticked for the maintenance job by hand."""
import django.core.validators
import django.db.models.deletion
import django.utils.timezone
import quality.models.claims
from django.conf import settings
from django.db import migrations, models


URGENCIES = [("عاجل", 4, "bad"), ("مهم", 24, "mid"), ("عادي", 72, "good")]
CAPS = ["claim.view", "claim.edit", "claim.delete", "claim_work.edit", "claim_settings.edit"]
# who starts with each new permission: the holders of any of these
STARTS_WITH = {"claim.view": {"report.quality.view", "report.maintenance.view"},
               "claim.edit": {"report.quality.capa"},
               "claim_settings.edit": {"approval_settings.edit"}}


def _holders(apps):
    """Everything that keeps a list of permissions: the jobs, hand-picked users, a department's starting ones."""
    for model in ("Role", "Profile", "Department"):
        for row in apps.get_model("quality", model).objects.all():
            if isinstance(row.caps, list):
                yield row


def start(apps, schema_editor):
    for name, hours, tone in URGENCIES:
        apps.get_model("quality", "ClaimUrgency").objects.create(name=name, hours=hours, tone=tone)
    for row in _holders(apps):
        new = [cap for cap, those in STARTS_WITH.items() if those & set(row.caps) and cap not in row.caps]
        if "claim.edit" in new and "claim.view" not in row.caps + new:
            new.append("claim.view")
        if new:
            row.caps = row.caps + new
            row.save(update_fields=["caps"])


def take_back(apps, schema_editor):
    for row in _holders(apps):
        if any(c in row.caps for c in CAPS):
            row.caps = [c for c in row.caps if c not in CAPS]
            row.save(update_fields=["caps"])


class Migration(migrations.Migration):

    dependencies = [
        ("quality", "0093_delivery_replies"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ClaimUrgency",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "name",
                    models.CharField(max_length=40, unique=True, verbose_name="الاسم"),
                ),
                (
                    "hours",
                    models.PositiveIntegerField(
                        default=24,
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(2000),
                        ],
                        verbose_name="الرد خلال (ساعة)",
                    ),
                ),
                (
                    "tone",
                    models.CharField(
                        choices=[("bad", "أحمر"), ("mid", "أصفر"), ("good", "أخضر")],
                        default="mid",
                        max_length=5,
                        verbose_name="اللون",
                    ),
                ),
                ("active", models.BooleanField(default=True, verbose_name="شغّال")),
            ],
            options={
                "verbose_name": "درجة استعجال (البلاغات)",
                "verbose_name_plural": "درجات الاستعجال (البلاغات)",
                "ordering": ["hours", "id"],
            },
        ),
        migrations.AddField(
            model_name="evaluationline",
            name="claimed_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.CreateModel(
            name="Claim",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "equipment",
                    models.CharField(max_length=120, verbose_name="المعدة أو المكان"),
                ),
                ("problem", models.TextField(verbose_name="المشكلة")),
                (
                    "interim",
                    models.TextField(
                        blank=True, verbose_name="التصرف المؤقت لحد الإصلاح"
                    ),
                ),
                ("urgency_name", models.CharField(blank=True, max_length=40)),
                (
                    "state",
                    models.CharField(
                        choices=[
                            ("new", "مستني رد الصيانة"),
                            ("working", "جاري التنفيذ"),
                            ("parts", "مستني قطعة غيار"),
                            ("fixed", "اتصلح، مستني تأكيد الفرع"),
                            ("closed", "اتقفل"),
                        ],
                        db_index=True,
                        default="new",
                        max_length=8,
                        verbose_name="الحالة",
                    ),
                ),
                (
                    "opened_at",
                    models.DateTimeField(
                        default=django.utils.timezone.now, verbose_name="اتفتح"
                    ),
                ),
                (
                    "due",
                    models.DateField(
                        blank=True, null=True, verbose_name="ميعاد الإصلاح"
                    ),
                ),
                ("deadline", models.DateTimeField(blank=True, null=True)),
                ("late_step", models.PositiveSmallIntegerField(default=0)),
                ("fixed_at", models.DateTimeField(blank=True, null=True)),
                ("closed_at", models.DateTimeField(blank=True, null=True)),
                ("reopened", models.PositiveSmallIntegerField(default=0)),
                (
                    "branch",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="claims",
                        to="quality.branch",
                        verbose_name="الفرع",
                    ),
                ),
                (
                    "item",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to="quality.item",
                        verbose_name="البند المتأثر",
                    ),
                ),
                (
                    "opened_by",
                    models.ForeignKey(
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "urgency",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to="quality.claimurgency",
                        verbose_name="الاستعجال",
                    ),
                ),
            ],
            options={
                "verbose_name": "بلاغ",
                "verbose_name_plural": "البلاغات",
                "ordering": ["-opened_at", "-id"],
            },
        ),
        migrations.AddField(
            model_name="evaluationline",
            name="claim",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="lines",
                to="quality.claim",
            ),
        ),
        migrations.CreateModel(
            name="ClaimEvent",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("text", models.CharField(max_length=500)),
                ("at", models.DateTimeField(default=django.utils.timezone.now)),
                (
                    "claim",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="events",
                        to="quality.claim",
                    ),
                ),
                (
                    "user",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": ["at", "id"],
            },
        ),
        migrations.CreateModel(
            name="ClaimPhoto",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("after", models.BooleanField(default=False)),
                (
                    "image",
                    models.ImageField(
                        height_field="height",
                        upload_to=quality.models.claims.claim_photo_path,
                        verbose_name="صورة",
                        width_field="width",
                    ),
                ),
                ("width", models.PositiveIntegerField(editable=False, null=True)),
                ("height", models.PositiveIntegerField(editable=False, null=True)),
                ("size_bytes", models.PositiveIntegerField(default=0)),
                ("original_bytes", models.PositiveIntegerField(default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "claim",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="photos",
                        to="quality.claim",
                    ),
                ),
            ],
            options={
                "ordering": ["id"],
            },
        ),
        migrations.CreateModel(
            name="ClaimSettings",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "enabled",
                    models.BooleanField(default=True, verbose_name="البلاغات شغالة"),
                ),
                (
                    "score_on",
                    models.BooleanField(
                        default=True,
                        help_text="بعد ما المشرف يأكد في الزيارة إنها نفس المشكلة.",
                        verbose_name="درجة العطل المبلّغ عنه تتنقل من الفرع للصيانة",
                    ),
                ),
                (
                    "kinds",
                    models.JSONField(
                        blank=True,
                        default=quality.models.claims._claim_kinds,
                        verbose_name="في تقارير",
                    ),
                ),
                (
                    "working_days",
                    models.BooleanField(
                        default=False,
                        verbose_name="أيام الإجازة مش بتتحسب في مهلة الرد",
                    ),
                ),
                (
                    "escalate_hours",
                    models.PositiveIntegerField(
                        default=24,
                        help_text="من وقت ما الميعاد يعدي.",
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(2000),
                        ],
                        verbose_name="تصعيد لو فضل متأخر (ساعة)",
                    ),
                ),
                (
                    "need_photo",
                    models.BooleanField(default=False, verbose_name="لازم صورة للعطل"),
                ),
                (
                    "max_photos",
                    models.PositiveIntegerField(
                        default=5,
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(20),
                        ],
                        verbose_name="أقصى عدد صور في المرة",
                    ),
                ),
                (
                    "evidence_days",
                    models.PositiveIntegerField(
                        default=30,
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(365),
                        ],
                        verbose_name="بلاغات آخر (يوم) كإثبات",
                    ),
                ),
                (
                    "department",
                    models.ForeignKey(
                        blank=True,
                        help_text="الدرجة بتتنقل عليها، وبنودها المفتوحة بتظهر جنب البلاغات.",
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to="quality.department",
                        verbose_name="إدارة الصيانة",
                    ),
                ),
                (
                    "evidence_item",
                    models.ForeignKey(
                        blank=True,
                        help_text="عدد بلاغات الفرع بيظهر جنبه للمشرف كإثبات جاهز.",
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to="quality.item",
                        verbose_name="بند «توثيق طلبات الصيانة»",
                    ),
                ),
            ],
            options={
                "verbose_name": "إعدادات البلاغات",
                "verbose_name_plural": "إعدادات البلاغات",
            },
        ),
        migrations.RunPython(start, take_back),
    ]
