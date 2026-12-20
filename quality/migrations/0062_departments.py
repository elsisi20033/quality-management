"""Departments (الإدارات): a table of the company's departments, and each job (Role) says which one it is in.
Starts with the four departments the company runs today and puts the existing jobs in them:
الجودة، التشغيل (the branch manager and the operations jobs above them), الكول سنتر، الدليفري.
مدير النظام and «الإدارة (عرض فقط)» stay above the departments."""
import django.db.models.deletion
from django.db import migrations, models

# (name, icon, short description, the built-in jobs in it)
DEPARTMENTS = [
    ("الجودة", "🛡", "تقييمات الفروع والاعتماد والموردين", ["quality_manager", "inspector"]),
    ("التشغيل", "🏪", "مديرين الفروع ومديرين التشغيل", ["branch_manager"]),
    ("الكول سنتر", "📞", "تسجيل الشكاوى والفيد باك", ["cs_manager", "cs_supervisor", "cs_feedback"]),
    ("الدليفري", "🛵", "التوصيل والطيارين", ["delivery_manager", "delivery_supervisor"]),
]


def _operations_jobs(Role):
    """The jobs between the branch manager and the system admin that are not quality ones (no «items.edit»): the
    operations managers, found the same way as migration 0050."""
    out = []
    role = Role.objects.filter(code="branch_manager").select_related("parent").first()
    while role is not None and role.parent_id:
        role = role.parent
        if role.code == "admin":
            break
        if "items.edit" not in (role.caps or []):
            out.append(role.code)
    return out


def seed(apps, schema_editor):
    Role = apps.get_model("quality", "Role")
    Department = apps.get_model("quality", "Department")
    for order, (name, icon, help_, codes) in enumerate(DEPARTMENTS):
        dept, _ = Department.objects.get_or_create(name=name, defaults={"icon": icon, "help": help_, "order": order})
        if name == "التشغيل":
            codes = codes + _operations_jobs(Role)
        # only jobs not already given a department
        Role.objects.filter(code__in=codes, department=None).update(department=dept)


class Migration(migrations.Migration):

    dependencies = [
        ("quality", "0061_complaint_charge_branch"),
    ]

    operations = [
        migrations.CreateModel(
            name="Department",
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
                        max_length=80, unique=True, verbose_name="اسم الإدارة"
                    ),
                ),
                (
                    "icon",
                    models.CharField(blank=True, max_length=8, verbose_name="أيقونة"),
                ),
                (
                    "help",
                    models.CharField(blank=True, max_length=200, verbose_name="وصف"),
                ),
                ("active", models.BooleanField(default=True, verbose_name="شغّالة")),
                (
                    "order",
                    models.PositiveIntegerField(default=0, verbose_name="الترتيب"),
                ),
            ],
            options={
                "verbose_name": "إدارة",
                "verbose_name_plural": "الإدارات",
                "ordering": ["order", "id"],
            },
        ),
        migrations.AddField(
            model_name="role",
            name="department",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="jobs",
                to="quality.department",
                verbose_name="الإدارة",
            ),
        ),
        migrations.RunPython(seed, migrations.RunPython.noop),
    ]
