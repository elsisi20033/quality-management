"""«الإعدادات العامة» (GeneralSettings), the limits of the protection checks in SecuritySettings, and «الافتراضي»
for the complaints' order channels: the channel that was the default in the code (Hotline) is ticked."""

import django.core.validators
import quality.models.general
from django.db import migrations, models


def tick_hotline(apps, schema_editor):
    Option = apps.get_model("quality", "ComplaintOption")
    Option.objects.filter(kind="channel", name="Hotline").update(flag=True)


class Migration(migrations.Migration):

    dependencies = [
        ("quality", "0058_alert_settings"),
    ]

    operations = [
        migrations.CreateModel(
            name="GeneralSettings",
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
                    "grade_good",
                    models.PositiveIntegerField(
                        default=90,
                        help_text="النسبة دي أو أكتر = ممتاز (أخضر).",
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(100),
                        ],
                        verbose_name="«ممتاز» من",
                    ),
                ),
                (
                    "grade_mid",
                    models.PositiveIntegerField(
                        default=75,
                        help_text="من النسبة دي لحد «ممتاز» = مقبول (أصفر)، وأقل منها = ضعيف (أحمر).",
                        validators=[
                            django.core.validators.MinValueValidator(0),
                            django.core.validators.MaxValueValidator(100),
                        ],
                        verbose_name="«مقبول» من",
                    ),
                ),
                (
                    "target_near",
                    models.PositiveIntegerField(
                        default=5,
                        help_text="عدد النقط تحت الهدف اللي لسه بيتحسب «قريب».",
                        validators=[
                            django.core.validators.MinValueValidator(0),
                            django.core.validators.MaxValueValidator(50),
                        ],
                        verbose_name="«قريب من الهدف» لحد",
                    ),
                ),
                (
                    "weekend",
                    models.JSONField(
                        blank=True,
                        default=quality.models.general._weekend,
                        help_text="الأيام دي مش بتتحسب في مدد الاعتماد لما «أيام العمل بس» تكون شغالة.",
                        verbose_name="أيام الإجازة",
                    ),
                ),
                (
                    "night_from",
                    models.PositiveIntegerField(
                        default=20,
                        help_text="بنظام 24 ساعة: 20 = 8 بالليل.",
                        validators=[
                            django.core.validators.MinValueValidator(0),
                            django.core.validators.MaxValueValidator(23),
                        ],
                        verbose_name="الزيارة الليلية من الساعة",
                    ),
                ),
                (
                    "night_to",
                    models.PositiveIntegerField(
                        default=3,
                        validators=[
                            django.core.validators.MinValueValidator(0),
                            django.core.validators.MaxValueValidator(23),
                        ],
                        verbose_name="لحد الساعة",
                    ),
                ),
                (
                    "photos_item",
                    models.PositiveIntegerField(
                        default=5,
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(30),
                        ],
                        verbose_name="أقصى صور للبند في التقرير",
                    ),
                ),
                (
                    "photos_action",
                    models.PositiveIntegerField(
                        default=3,
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(30),
                        ],
                        verbose_name="أقصى صور للإجراء التصحيحي",
                    ),
                ),
                (
                    "photos_complaint",
                    models.PositiveIntegerField(
                        default=6,
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(30),
                        ],
                        verbose_name="أقصى صور للشكوى",
                    ),
                ),
                (
                    "photos_supplier",
                    models.PositiveIntegerField(
                        default=10,
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(30),
                        ],
                        verbose_name="أقصى صور لتقييم المورد",
                    ),
                ),
                (
                    "photos_report",
                    models.PositiveIntegerField(
                        default=6,
                        help_text="آخر الصور اللي بتظهر لكل مشكلة في التقرير والـPDF.",
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(30),
                        ],
                        verbose_name="صور كل مشكلة في تقرير الفترة",
                    ),
                ),
                (
                    "image_side",
                    models.PositiveIntegerField(
                        default=1600,
                        help_text="الصور بتصغر للمقاس ده قبل ما تتحفظ.",
                        validators=[
                            django.core.validators.MinValueValidator(400),
                            django.core.validators.MaxValueValidator(4000),
                        ],
                        verbose_name="أطول ضلع للصورة (بكسل)",
                    ),
                ),
                (
                    "upload_mb",
                    models.PositiveIntegerField(
                        default=20,
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(100),
                        ],
                        verbose_name="أكبر صورة ممكن تترفع (ميجا)",
                    ),
                ),
                (
                    "image_quality",
                    models.PositiveIntegerField(
                        default=75,
                        help_text="أعلى = أوضح ومساحة أكبر.",
                        validators=[
                            django.core.validators.MinValueValidator(30),
                            django.core.validators.MaxValueValidator(95),
                        ],
                        verbose_name="جودة الصورة (%)",
                    ),
                ),
                (
                    "geo_accuracy_m",
                    models.PositiveIntegerField(
                        default=300,
                        help_text="لو دقة الموبايل أسوأ من كده مش بنقول إنه كان بره الفرع.",
                        validators=[
                            django.core.validators.MinValueValidator(20),
                            django.core.validators.MaxValueValidator(5000),
                        ],
                        verbose_name="أقل دقة تثبت إنه بره الفرع (متر)",
                    ),
                ),
                (
                    "geo_stale_min",
                    models.PositiveIntegerField(
                        default=10,
                        help_text="في الشيفت ومفيش مكان وصل المدة دي = البرنامج مقفول أو الموقع مقفول.",
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(240),
                        ],
                        verbose_name="من غير مكان لمدة (دقيقة)",
                    ),
                ),
                (
                    "geo_same_place_m",
                    models.PositiveIntegerField(
                        default=30,
                        validators=[
                            django.core.validators.MinValueValidator(0),
                            django.core.validators.MaxValueValidator(1000),
                        ],
                        verbose_name="فروع في نفس المكان لو المسافة أقل من (متر)",
                    ),
                ),
                (
                    "online_minutes",
                    models.PositiveIntegerField(
                        default=3,
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(60),
                        ],
                        verbose_name="متصل لو فتح البرنامج من آخر (دقيقة)",
                    ),
                ),
                (
                    "plan_days",
                    models.PositiveIntegerField(
                        default=28,
                        validators=[
                            django.core.validators.MinValueValidator(7),
                            django.core.validators.MaxValueValidator(365),
                        ],
                        verbose_name="الالتزام بالخطة عن آخر (يوم)",
                    ),
                ),
                (
                    "problem_branches",
                    models.PositiveIntegerField(
                        default=3,
                        validators=[
                            django.core.validators.MinValueValidator(2),
                            django.core.validators.MaxValueValidator(50),
                        ],
                        verbose_name="مشكلة على مستوى الشركة لو في فروع على الأقل",
                    ),
                ),
                (
                    "procedure_rate",
                    models.PositiveIntegerField(
                        default=50,
                        help_text="لو المشكلة في النسبة دي من الزيارات أو أكتر يبقى السبب في الإجراء، وأقل = تدريب.",
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(100),
                        ],
                        verbose_name="مشكلة إجراءات لو في نسبة زيارات (%)",
                    ),
                ),
                (
                    "dashboard_period",
                    models.CharField(
                        default="month",
                        max_length=10,
                        verbose_name="فترة اللوحة لما تتفتح",
                    ),
                ),
                (
                    "analysis_period",
                    models.CharField(
                        default="180",
                        max_length=10,
                        verbose_name="فترة التحليل لما يتفتح",
                    ),
                ),
                (
                    "analysis_top",
                    models.PositiveIntegerField(
                        default=10,
                        validators=[
                            django.core.validators.MinValueValidator(3),
                            django.core.validators.MaxValueValidator(50),
                        ],
                        verbose_name="عدد البنود في قوايم التحليل",
                    ),
                ),
                (
                    "capa_suggestions",
                    models.PositiveIntegerField(
                        default=6,
                        help_text="عدد الاقتراحات من إجراءات اتقبلت قبل كده.",
                        validators=[
                            django.core.validators.MinValueValidator(0),
                            django.core.validators.MaxValueValidator(20),
                        ],
                        verbose_name="اقتراحات الإجراء التصحيحي",
                    ),
                ),
                (
                    "server_limits",
                    models.JSONField(
                        blank=True,
                        default=quality.models.general._server_limits,
                        verbose_name="حدود موارد الجهاز",
                    ),
                ),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "verbose_name": "الإعدادات العامة",
                "verbose_name_plural": "الإعدادات العامة",
            },
        ),
        migrations.AddField(
            model_name="securitysettings",
            name="burst2_pages",
            field=models.PositiveIntegerField(
                default=10,
                validators=[
                    django.core.validators.MinValueValidator(2),
                    django.core.validators.MaxValueValidator(200),
                ],
                verbose_name="أو عدد صفحات",
            ),
        ),
        migrations.AddField(
            model_name="securitysettings",
            name="burst2_seconds",
            field=models.PositiveIntegerField(
                default=20,
                validators=[
                    django.core.validators.MinValueValidator(1),
                    django.core.validators.MaxValueValidator(3600),
                ],
                verbose_name="في عدد ثواني",
            ),
        ),
        migrations.AddField(
            model_name="securitysettings",
            name="burst_pages",
            field=models.PositiveIntegerField(
                default=5,
                validators=[
                    django.core.validators.MinValueValidator(2),
                    django.core.validators.MaxValueValidator(100),
                ],
                verbose_name="فتح آلي: عدد صفحات",
            ),
        ),
        migrations.AddField(
            model_name="securitysettings",
            name="burst_seconds",
            field=models.PositiveIntegerField(
                default=3,
                validators=[
                    django.core.validators.MinValueValidator(1),
                    django.core.validators.MaxValueValidator(600),
                ],
                verbose_name="في عدد ثواني",
            ),
        ),
        migrations.AddField(
            model_name="securitysettings",
            name="idle_gap",
            field=models.PositiveIntegerField(
                default=180,
                validators=[
                    django.core.validators.MinValueValidator(30),
                    django.core.validators.MaxValueValidator(3600),
                ],
                verbose_name="ثواني من غير صفحات تقفل «الزيارة»",
            ),
        ),
        migrations.AddField(
            model_name="securitysettings",
            name="keep_hits_days",
            field=models.PositiveIntegerField(
                default=14,
                validators=[
                    django.core.validators.MinValueValidator(1),
                    django.core.validators.MaxValueValidator(365),
                ],
                verbose_name="سجل الصفحات يتشال بعد (يوم)",
            ),
        ),
        migrations.AddField(
            model_name="securitysettings",
            name="periodic_max",
            field=models.PositiveIntegerField(
                default=130,
                validators=[
                    django.core.validators.MinValueValidator(1),
                    django.core.validators.MaxValueValidator(1440),
                ],
                verbose_name="لحد (دقيقة)",
            ),
        ),
        migrations.AddField(
            model_name="securitysettings",
            name="periodic_min",
            field=models.PositiveIntegerField(
                default=4,
                validators=[
                    django.core.validators.MinValueValidator(1),
                    django.core.validators.MaxValueValidator(600),
                ],
                verbose_name="الفترة بين الزيارات من (دقيقة)",
            ),
        ),
        migrations.AddField(
            model_name="securitysettings",
            name="periodic_slack",
            field=models.PositiveIntegerField(
                default=90,
                validators=[
                    django.core.validators.MinValueValidator(0),
                    django.core.validators.MaxValueValidator(3600),
                ],
                verbose_name="فرق مسموح بين الفترات (ثانية)",
            ),
        ),
        migrations.AddField(
            model_name="securitysettings",
            name="periodic_slack_pct",
            field=models.PositiveIntegerField(
                default=10,
                validators=[
                    django.core.validators.MinValueValidator(0),
                    django.core.validators.MaxValueValidator(100),
                ],
                verbose_name="أو (% من الفترة)",
            ),
        ),
        migrations.AddField(
            model_name="securitysettings",
            name="periodic_visits",
            field=models.PositiveIntegerField(
                default=6,
                validators=[
                    django.core.validators.MinValueValidator(3),
                    django.core.validators.MaxValueValidator(50),
                ],
                verbose_name="زيارات ورا بعض بنفس الفترة بالظبط",
            ),
        ),
        migrations.AddField(
            model_name="securitysettings",
            name="same_page_count",
            field=models.PositiveIntegerField(
                default=6,
                validators=[
                    django.core.validators.MinValueValidator(2),
                    django.core.validators.MaxValueValidator(100),
                ],
                verbose_name="نفس الصفحة: عدد مرات",
            ),
        ),
        migrations.AddField(
            model_name="securitysettings",
            name="same_page_seconds",
            field=models.PositiveIntegerField(
                default=60,
                validators=[
                    django.core.validators.MinValueValidator(1),
                    django.core.validators.MaxValueValidator(3600),
                ],
                verbose_name="في عدد ثواني",
            ),
        ),
        migrations.AddField(
            model_name="securitysettings",
            name="scan_404_count",
            field=models.PositiveIntegerField(
                default=20,
                validators=[
                    django.core.validators.MinValueValidator(3),
                    django.core.validators.MaxValueValidator(1000),
                ],
                verbose_name="سكانر: صفحات مش موجودة",
            ),
        ),
        migrations.AddField(
            model_name="securitysettings",
            name="scan_404_seconds",
            field=models.PositiveIntegerField(
                default=60,
                validators=[
                    django.core.validators.MinValueValidator(5),
                    django.core.validators.MaxValueValidator(3600),
                ],
                verbose_name="في عدد ثواني",
            ),
        ),
        migrations.AddField(
            model_name="securitysettings",
            name="scan_block_hours",
            field=models.PositiveIntegerField(
                default=24,
                validators=[
                    django.core.validators.MinValueValidator(1),
                    django.core.validators.MaxValueValidator(720),
                ],
                verbose_name="يتمنع العنوان لمدة (ساعة)",
            ),
        ),
        migrations.RunPython(tick_hotline, migrations.RunPython.noop),
    ]
