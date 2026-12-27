"""«المحاضر» of the legal affairs (quality/legal/): the records, and the lists of penalties and endings."""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("quality", "0129_legal_affairs"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="LegalEnding",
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
                    models.CharField(max_length=60, unique=True, verbose_name="الاسم"),
                ),
                (
                    "order",
                    models.PositiveSmallIntegerField(default=0, verbose_name="الترتيب"),
                ),
                ("active", models.BooleanField(default=True, verbose_name="شغّال")),
            ],
            options={
                "verbose_name": "نهاية حكم من غير عقوبة (المحاضر)",
                "verbose_name_plural": "نهايات الحكم من غير عقوبة",
                "ordering": ["order", "id"],
            },
        ),
        migrations.CreateModel(
            name="LegalPenalty",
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
                    models.CharField(
                        max_length=60, unique=True, verbose_name="العقوبة"
                    ),
                ),
                (
                    "units",
                    models.CharField(
                        default="جنيه",
                        help_text="وحدة واحدة، أو كذا وحدة وبينهم فاصلة: يوم، أسبوع، شهر، سنة",
                        max_length=120,
                        verbose_name="بتتحسب بإيه",
                    ),
                ),
                (
                    "may_be_open",
                    models.BooleanField(
                        default=False, verbose_name="ينفع تبقى مدة مفتوحة"
                    ),
                ),
                (
                    "order",
                    models.PositiveSmallIntegerField(default=0, verbose_name="الترتيب"),
                ),
                ("active", models.BooleanField(default=True, verbose_name="شغّال")),
            ],
            options={
                "verbose_name": "عقوبة (المحاضر)",
                "verbose_name_plural": "عقوبات المحاضر",
                "ordering": ["order", "id"],
            },
        ),
        migrations.CreateModel(
            name="LegalCase",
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
                ("made_on", models.DateField(verbose_name="تاريخ تحرير المحضر")),
                ("kind", models.CharField(max_length=200, verbose_name="نوع القضية")),
                (
                    "authority",
                    models.CharField(max_length=200, verbose_name="الجهة المحررة"),
                ),
                (
                    "partial_no",
                    models.CharField(
                        blank=True, max_length=60, verbose_name="رقم القضية: الجزئي"
                    ),
                ),
                (
                    "appeal_no",
                    models.CharField(
                        blank=True, max_length=60, verbose_name="رقم القضية: المستأنف"
                    ),
                ),
                (
                    "hearing_on",
                    models.DateField(
                        blank=True, null=True, verbose_name="تاريخ الجلسة"
                    ),
                ),
                (
                    "first_text",
                    models.TextField(blank=True, verbose_name="نص حكم أول درجة"),
                ),
                (
                    "first_ending",
                    models.CharField(
                        blank=True, max_length=60, verbose_name="حكم أول درجة انتهى بـ"
                    ),
                ),
                (
                    "first_penalties",
                    models.JSONField(
                        blank=True, default=list, verbose_name="عقوبات أول درجة"
                    ),
                ),
                (
                    "second_text",
                    models.TextField(blank=True, verbose_name="نص حكم تاني درجة"),
                ),
                (
                    "second_ending",
                    models.CharField(
                        blank=True, max_length=60, verbose_name="حكم تاني درجة انتهى بـ"
                    ),
                ),
                (
                    "second_penalties",
                    models.JSONField(
                        blank=True, default=list, verbose_name="عقوبات تاني درجة"
                    ),
                ),
                (
                    "stage",
                    models.CharField(
                        choices=[
                            ("waiting", "مستني الجلسة"),
                            ("first", "حكم أول درجة"),
                            ("second", "حكم تاني درجة"),
                        ],
                        db_index=True,
                        default="waiting",
                        editable=False,
                        max_length=10,
                        verbose_name="الحالة",
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "branch",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="legal_cases",
                        to="quality.branch",
                        verbose_name="الفرع",
                    ),
                ),
                (
                    "created_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "updated_by",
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
                "verbose_name": "محضر",
                "verbose_name_plural": "المحاضر",
                "ordering": ["-made_on", "-id"],
            },
        ),
    ]
