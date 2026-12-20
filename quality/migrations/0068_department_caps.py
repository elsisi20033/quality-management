"""Each department keeps the permissions a new job in it starts with. They start as what every job already in the
department has in common (nothing more than any of them), and are changed on the department's page."""
from django.db import migrations, models


def seed(apps, schema_editor):
    Role = apps.get_model("quality", "Role")
    Department = apps.get_model("quality", "Department")
    for dept in Department.objects.all():
        sets = [set(r.caps or []) for r in Role.objects.filter(department=dept)]
        if sets and not dept.caps:
            common = set.intersection(*sets)
            dept.caps = sorted(common)
            dept.save(update_fields=["caps"])


class Migration(migrations.Migration):

    dependencies = [
        ("quality", "0067_department_boards"),
    ]

    operations = [
        migrations.AddField(
            model_name="department",
            name="caps",
            field=models.JSONField(
                blank=True, default=list, verbose_name="صلاحيات البداية للوظايف الجديدة"
            ),
        ),
        migrations.RunPython(seed, migrations.RunPython.noop),
    ]
