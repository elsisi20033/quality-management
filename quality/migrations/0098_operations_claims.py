"""Operations claims («البلاغات»): the opener's manager agrees and sends the claim to a department. When the company
already has the departments these claims are for (production, the warehouse, purchasing), they are chosen in the
settings, and their jobs may answer the claims sent to them; both can be changed in the app."""
import django.core.validators
import django.db.models.deletion
from django.db import migrations, models

DEPARTMENTS = ["الإنتاج", "المخازن", "المشتريات"]
CAPS = ["claim.view", "claim_work.edit"]


def start(apps, schema_editor):
    departments = apps.get_model("quality", "Department").objects.filter(name__in=DEPARTMENTS)
    if not departments:
        return
    Settings = apps.get_model("quality", "ClaimSettings")
    row = Settings.objects.order_by("pk").first() or Settings.objects.create()
    row.ops_departments.set(departments)
    for role in apps.get_model("quality", "Role").objects.filter(department__in=departments):
        role.caps = [*role.caps, *(c for c in CAPS if c not in role.caps)]
        role.save(update_fields=["caps"])


class Migration(migrations.Migration):

    dependencies = [
        ("quality", "0097_capa_item_by_item"),
    ]

    operations = [
        migrations.AddField(
            model_name="claim",
            name="dept",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="+",
                to="quality.department",
                verbose_name="الإدارة المسؤولة",
            ),
        ),
        migrations.AddField(
            model_name="claim",
            name="kind",
            field=models.CharField(
                choices=[("maintenance", "صيانة"), ("operations", "تشغيل")],
                default="maintenance",
                max_length=12,
                verbose_name="النوع",
            ),
        ),
        migrations.AddField(
            model_name="claim",
            name="routed_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="claim",
            name="suggested",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="+",
                to="quality.department",
                verbose_name="الجهة المقترحة",
            ),
        ),
        migrations.AddField(
            model_name="claimsettings",
            name="approve_hours",
            field=models.PositiveIntegerField(
                default=24,
                help_text="البلاغ العاجل بياخد مدته الأقصر.",
                validators=[
                    django.core.validators.MinValueValidator(1),
                    django.core.validators.MaxValueValidator(2000),
                ],
                verbose_name="المدير يوافق خلال (ساعة)",
            ),
        ),
        migrations.AddField(
            model_name="claimsettings",
            name="ops_departments",
            field=models.ManyToManyField(
                blank=True,
                help_text="لو مااخترتش، كل الإدارات تظهر للمدير.",
                related_name="+",
                to="quality.department",
                verbose_name="بلاغ التشغيل يتوجّه لـ",
            ),
        ),
        migrations.AddField(
            model_name="claimsettings",
            name="ops_on",
            field=models.BooleanField(
                default=True,
                help_text="مدير صاحب البلاغ بيوافق ويوجّهه للإدارة المسؤولة.",
                verbose_name="بلاغات التشغيل شغالة",
            ),
        ),
        migrations.AddField(
            model_name="claimsettings",
            name="ops_score_on",
            field=models.BooleanField(
                default=True,
                help_text="لو المدير وجّه البلاغ قبل الزيارة، والمشرف أكّد إنها نفس المشكلة.",
                verbose_name="درجة مشكلة التشغيل تتنقل من الفرع للإدارة المسؤولة",
            ),
        ),
        migrations.AlterField(
            model_name="claim",
            name="state",
            field=models.CharField(
                choices=[
                    ("approve", "مستني موافقة المدير"),
                    ("info", "محتاج تفاصيل من صاحبه"),
                    ("new", "مستني رد الإدارة"),
                    ("working", "جاري التنفيذ"),
                    ("parts", "مستني قطعة غيار"),
                    ("fixed", "اتحل، مستني التأكيد"),
                    ("closed", "اتقفل"),
                    ("rejected", "المدير رفضه"),
                ],
                db_index=True,
                default="new",
                max_length=8,
                verbose_name="الحالة",
            ),
        ),
        migrations.RunPython(start, migrations.RunPython.noop),
    ]
