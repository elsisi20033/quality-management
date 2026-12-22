"""«الإنذار المبكر»: its settings, the warnings, and its permission. «يشوف» starts with everyone who may open a branch
report or the complaints (they see the same numbers there), «يعدّل» with whoever changes the weekly report's settings.
Changed afterwards from the jobs' and users' permissions like any other box."""
import django.core.validators
import django.db.models.deletion
import django.utils.timezone
import quality.models.early
from django.db import migrations, models


CAPS = ["early.view", "early.edit"]


def _holders(apps):
    """Everything that keeps a list of permissions: the jobs, hand-picked users, a department's starting ones."""
    for model in ("Role", "Profile", "Department"):
        for row in apps.get_model("quality", model).objects.all():
            if isinstance(row.caps, list):
                yield row


def grant(apps, schema_editor):
    by_person = set(apps.get_model("quality", "ReportType").objects.filter(audience="chain")
                    .values_list("key", flat=True)) | {"visit"}
    for row in _holders(apps):
        caps = set(row.caps)
        reports = {c for c in caps if c.startswith("report.") and c.endswith(".view")
                   and c.split(".")[1] not in by_person}
        new = []
        if reports or "complaint.view" in caps:
            new.append("early.view")
        if "digest.edit" in caps:
            new += CAPS
        new = [c for c in dict.fromkeys(new) if c not in caps]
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
        ("quality", "0088_rating_limits"),
    ]

    operations = [
        migrations.CreateModel(
            name="EarlySettings",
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
                    models.BooleanField(
                        default=True, verbose_name="الإنذار المبكر شغال"
                    ),
                ),
                (
                    "score_on",
                    models.BooleanField(
                        default=True, verbose_name="إنذار لما التقييم ينزل"
                    ),
                ),
                (
                    "drop_points",
                    models.PositiveIntegerField(
                        default=10,
                        help_text="مثلاً من 90% لـ 80% = 10 نقط.",
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(100),
                        ],
                        verbose_name="ينزل كام نقطة",
                    ),
                ),
                (
                    "recent_visits",
                    models.PositiveIntegerField(
                        default=2,
                        help_text="زيارة واحدة = إنذار أسرع، بس ممكن يكون يوم وحش وخلاص.",
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(10),
                        ],
                        verbose_name="متوسط آخر كام زيارة",
                    ),
                ),
                (
                    "base_visits",
                    models.PositiveIntegerField(
                        default=4,
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(30),
                        ],
                        verbose_name="نقارنه بكام زيارة قبلهم",
                    ),
                ),
                (
                    "look_back_days",
                    models.PositiveIntegerField(
                        default=90,
                        help_text="الزيارات الأقدم من كده مش بتتحسب.",
                        validators=[
                            django.core.validators.MinValueValidator(7),
                            django.core.validators.MaxValueValidator(365),
                        ],
                        verbose_name="الزيارات من آخر (يوم)",
                    ),
                ),
                (
                    "kinds",
                    models.JSONField(
                        blank=True,
                        default=quality.models.early._early_kinds,
                        verbose_name="التقارير اللي بنتابعها",
                    ),
                ),
                (
                    "complaints_on",
                    models.BooleanField(
                        default=True, verbose_name="إنذار لما الشكاوى تزيد"
                    ),
                ),
                (
                    "complaint_days",
                    models.PositiveIntegerField(
                        default=7,
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(60),
                        ],
                        verbose_name="شكاوى آخر (يوم)",
                    ),
                ),
                (
                    "complaint_rise",
                    models.PositiveIntegerField(
                        default=50,
                        help_text="50 = لو المعتاد 4 شكاوى، الإنذار من 6.",
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(1000),
                        ],
                        verbose_name="تزيد عن المعتاد بنسبة (%)",
                    ),
                ),
                (
                    "complaint_min",
                    models.PositiveIntegerField(
                        default=3,
                        help_text="علشان شكوى أو اتنين ميعملوش إنذار.",
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(100),
                        ],
                        verbose_name="أقل عدد شكاوى للإنذار",
                    ),
                ),
                (
                    "complaint_periods",
                    models.PositiveIntegerField(
                        default=4,
                        help_text="4 فترات × 7 أيام = الشهر اللي قبلها.",
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(26),
                        ],
                        verbose_name="المعتاد = متوسط كام فترة قبلها",
                    ),
                ),
                (
                    "check_hours",
                    models.PositiveIntegerField(
                        default=3,
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(168),
                        ],
                        verbose_name="نراجع الفروع كل (ساعة)",
                    ),
                ),
                (
                    "quiet_days",
                    models.PositiveIntegerField(
                        default=7,
                        help_text="لو الفرع اتحسن ورجع نزل في المدة دي.",
                        validators=[
                            django.core.validators.MinValueValidator(0),
                            django.core.validators.MaxValueValidator(90),
                        ],
                        verbose_name="مانبعتش نفس الإنذار تاني قبل (يوم)",
                    ),
                ),
                (
                    "group_over",
                    models.PositiveIntegerField(
                        default=3,
                        help_text="إنذارات جديدة للشخص في نفس المرة.",
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(50),
                        ],
                        verbose_name="نجمّعهم في تنبيه واحد لو أكتر من",
                    ),
                ),
                (
                    "ended_days",
                    models.PositiveIntegerField(
                        default=30,
                        validators=[
                            django.core.validators.MinValueValidator(0),
                            django.core.validators.MaxValueValidator(365),
                        ],
                        verbose_name="الإنذار اللي خلص يفضل ظاهر (يوم)",
                    ),
                ),
                (
                    "last_check",
                    models.DateTimeField(blank=True, editable=False, null=True),
                ),
            ],
            options={
                "verbose_name": "إعدادات الإنذار المبكر",
                "verbose_name_plural": "إعدادات الإنذار المبكر",
            },
        ),
        migrations.CreateModel(
            name="EarlyWarning",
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
                    "kind",
                    models.CharField(
                        choices=[
                            ("score", "التقييم نزل"),
                            ("complaints", "الشكاوى زادت"),
                        ],
                        max_length=12,
                        verbose_name="النوع",
                    ),
                ),
                (
                    "report",
                    models.CharField(blank=True, max_length=30, verbose_name="التقرير"),
                ),
                (
                    "before",
                    models.DecimalField(
                        decimal_places=1, max_digits=7, verbose_name="كان"
                    ),
                ),
                (
                    "now",
                    models.DecimalField(
                        decimal_places=1, max_digits=7, verbose_name="بقى"
                    ),
                ),
                (
                    "span",
                    models.PositiveIntegerField(verbose_name="عن كام زيارة / يوم"),
                ),
                (
                    "started_at",
                    models.DateTimeField(
                        default=django.utils.timezone.now, verbose_name="بدأ"
                    ),
                ),
                (
                    "ended_at",
                    models.DateTimeField(blank=True, null=True, verbose_name="خلص"),
                ),
                (
                    "branch",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="early_warnings",
                        to="quality.branch",
                        verbose_name="الفرع",
                    ),
                ),
            ],
            options={
                "verbose_name": "إنذار مبكر",
                "verbose_name_plural": "الإنذارات المبكرة",
                "ordering": ["-started_at", "-id"],
                "constraints": [
                    models.UniqueConstraint(
                        condition=models.Q(("ended_at", None)),
                        fields=("branch", "kind", "report"),
                        name="one_open_early_warning",
                    )
                ],
            },
        ),
        migrations.RunPython(grant, take_back),
    ]
