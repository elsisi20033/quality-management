"""Each report type may belong to a department. The built-in ones start in theirs: the quality evaluation and the
maintenance report in الجودة, the branch visit (by branch and operations managers) in التشغيل."""
import django.db.models.deletion
from django.db import migrations, models

START = [("quality", "الجودة"), ("maintenance", "الجودة"), ("visit", "التشغيل")]


def seed(apps, schema_editor):
    ReportType = apps.get_model("quality", "ReportType")
    Department = apps.get_model("quality", "Department")
    for key, name in START:
        dept = Department.objects.filter(name=name).first()
        if dept is not None:
            ReportType.objects.filter(key=key, department=None).update(department=dept)


class Migration(migrations.Migration):

    dependencies = [
        ("quality", "0065_complaint_departments_whole"),
    ]

    operations = [
        migrations.AddField(
            model_name="reporttype",
            name="department",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="report_types",
                to="quality.department",
                verbose_name="الإدارة",
            ),
        ),
        migrations.RunPython(seed, migrations.RunPython.noop),
    ]
