"""The types of maintenance work («نوع الصيانة»), the type of each claim and report line, and the settings of the
maintenance report (quality/maint/)."""

import django.core.validators
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("quality", "0124_complaint_talk_start"),
    ]

    operations = [
        migrations.CreateModel(
            name="MaintenanceType",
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
                    "order",
                    models.PositiveSmallIntegerField(default=0, verbose_name="الترتيب"),
                ),
                ("active", models.BooleanField(default=True, verbose_name="شغّال")),
            ],
            options={
                "verbose_name": "نوع صيانة",
                "verbose_name_plural": "أنواع الصيانة",
                "ordering": ["order", "id"],
            },
        ),
        migrations.AddField(
            model_name="claimsettings",
            name="report_most",
            field=models.PositiveIntegerField(
                default=300,
                validators=[
                    django.core.validators.MinValueValidator(10),
                    django.core.validators.MaxValueValidator(2000),
                ],
                verbose_name="أقصى عدد مشاكل في التقرير",
            ),
        ),
        migrations.AddField(
            model_name="claimsettings",
            name="report_note",
            field=models.TextField(
                blank=True,
                help_text="مثلاً: برجاء المعاينة وتحديد ميعاد التنفيذ.",
                verbose_name="كلام يظهر في أول التقرير",
            ),
        ),
        migrations.AddField(
            model_name="claimsettings",
            name="report_photos",
            field=models.PositiveIntegerField(
                default=3,
                help_text="صفر = من غير صور.",
                validators=[
                    django.core.validators.MinValueValidator(0),
                    django.core.validators.MaxValueValidator(20),
                ],
                verbose_name="أقصى عدد صور لكل مشكلة في التقرير",
            ),
        ),
        migrations.AddField(
            model_name="claimsettings",
            name="sort_remember",
            field=models.BooleanField(
                default=True,
                help_text="لو نفس البند ظهر تاني في زيارة جديدة لنفس الفرع.",
                verbose_name="المشكلة المتكررة تاخد نفس نوع آخر مرة",
            ),
        ),
        migrations.AddField(
            model_name="claim",
            name="maint_type",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="+",
                to="quality.maintenancetype",
                verbose_name="نوع الصيانة",
            ),
        ),
        migrations.AddField(
            model_name="evaluationline",
            name="maint_type",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="+",
                to="quality.maintenancetype",
            ),
        ),
    ]
