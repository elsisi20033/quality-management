"""One list of departments (3 of 3): the responsibles and the complaints point to the company's departments, and the
complaints' own list goes (0083 moved everything in it)."""
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("quality", "0083_move_complaint_departments")]
    operations = [
        migrations.RemoveField("complaintresponsible", "department"),
        migrations.RemoveField("complaint", "department_ref"),
        migrations.RenameField("complaintresponsible", "new_department", "department"),
        migrations.RenameField("complaint", "new_department_ref", "department_ref"),
        migrations.AlterField("complaintresponsible", "department", models.ForeignKey(
            blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="responsibles",
            to="quality.department", verbose_name="الإدارة")),
        migrations.AlterField("complaint", "department_ref", models.ForeignKey(
            blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="complaints",
            to="quality.department")),
        migrations.DeleteModel("ComplaintDepartment"),
    ]
