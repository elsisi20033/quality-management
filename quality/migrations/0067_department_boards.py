"""«لوحات الإدارات»: a board per department, and its part in the weekly report (on by default). The new permission
«departments.view» starts with the view-only management job and each department's head (a job of the department
whose own boss is outside it)."""
from django.db import migrations, models

CAP = "departments.view"


def grant(apps, schema_editor):
    Role = apps.get_model("quality", "Role")
    jobs = list(Role.objects.all())
    by_pk = {r.pk: r for r in jobs}
    for r in jobs:
        parent = by_pk.get(r.parent_id)
        head = r.department_id and (parent is None or parent.department_id != r.department_id)
        head = head and r.code != "branch_manager"   # under the quality manager in the chart, but heads no department
        if (head or r.code == "viewer") and CAP not in (r.caps or []):
            r.caps = list(r.caps or []) + [CAP]
            r.save(update_fields=["caps"])


class Migration(migrations.Migration):

    dependencies = [
        ("quality", "0066_report_type_department"),
    ]

    operations = [
        migrations.AddField(
            model_name="digestsettings",
            name="include_departments",
            field=models.BooleanField(
                default=True,
                verbose_name="الإدارات: تقارير كل إدارة قدام أهدافها وشكاويها",
            ),
        ),
        migrations.RunPython(grant, migrations.RunPython.noop),
    ]
