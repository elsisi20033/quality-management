"""Operations claims («البلاغات»): whoever approves the claim sends it to a department. When the company
already has the departments these claims are for (production, the warehouse, purchasing), they are chosen in the
settings, and their jobs may answer the claims sent to them. The managers above whoever opens claims start with the
permission to agree («يعتمد»). All of it can be changed in the app."""
import django.core.validators
import django.db.models.deletion
from django.db import migrations, models

DEPARTMENTS = ["الإنتاج", "المخازن", "المشتريات"]


def _give(apps, role, caps, needs=None):
    """Adds the permissions to a job, and, when `needs` is given, to its people whose permissions were picked by hand
    and have `needs` already. The others keep exactly what was picked for them."""
    people = apps.get_model("quality", "Profile").objects.filter(role=role.code).exclude(caps=None)
    for row in [role, *(p for p in people if needs and needs in p.caps)]:
        row.caps = [*row.caps, *(c for c in caps if c not in row.caps)]
        row.save(update_fields=["caps"])


def _above(role, by_pk):
    """The jobs above `role` in the chart, without those of another department (الجودة above مدير الفرع)."""
    family = lambda r: r.department and (r.department.parent_id or r.department_id)
    above = by_pk.get(role.parent_id)
    seen = set()
    while above and above.pk not in seen:
        seen.add(above.pk)
        if not (family(role) and family(above) and family(role) != family(above)):
            yield above
        above = by_pk.get(above.parent_id)


def start_approving(apps):
    """«يعتمد» starts with the managers above whoever opens claims, when they already see the claims."""
    by_pk = {r.pk: r for r in apps.get_model("quality", "Role").objects.select_related("department__parent")}
    managers = {m.pk for r in by_pk.values() if "claim.edit" in r.caps for m in _above(r, by_pk)}
    for pk in managers:
        if "claim.view" in by_pk[pk].caps:
            _give(apps, by_pk[pk], ["claim.approve"], needs="claim.view")


def start(apps, schema_editor):
    start_approving(apps)
    departments = apps.get_model("quality", "Department").objects.filter(name__in=DEPARTMENTS)
    if not departments:
        return
    Settings = apps.get_model("quality", "ClaimSettings")
    row = Settings.objects.order_by("pk").first() or Settings.objects.create()
    row.ops_departments.set(departments)
    for role in apps.get_model("quality", "Role").objects.filter(department__in=departments):
        _give(apps, role, ["claim.view", "claim_work.edit"])


class Migration(migrations.Migration):

    dependencies = [
        ("quality", "0098_auto_use_wait"),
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
                verbose_name="الموافقة خلال (ساعة)",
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
                help_text="اللي معاه «البلاغات — يعتمد» بيوافق ويوجّهه للإدارة المسؤولة.",
                verbose_name="بلاغات التشغيل شغالة",
            ),
        ),
        migrations.AddField(
            model_name="claimsettings",
            name="ops_score_on",
            field=models.BooleanField(
                default=True,
                help_text="لو البلاغ اتوجّه قبل الزيارة، والمشرف أكّد إنها نفس المشكلة.",
                verbose_name="درجة مشكلة التشغيل تتنقل من الفرع للإدارة المسؤولة",
            ),
        ),
        migrations.AlterField(
            model_name="claim",
            name="state",
            field=models.CharField(
                choices=[
                    ("approve", "مستني الموافقة"),
                    ("info", "محتاج تفاصيل من صاحبه"),
                    ("new", "مستني رد الإدارة"),
                    ("working", "جاري التنفيذ"),
                    ("parts", "مستني قطعة غيار"),
                    ("fixed", "اتحل، مستني التأكيد"),
                    ("closed", "اتقفل"),
                    ("rejected", "اترفض"),
                ],
                db_index=True,
                default="new",
                max_length=8,
                verbose_name="الحالة",
            ),
        ),
        migrations.RunPython(start, migrations.RunPython.noop),
    ]
