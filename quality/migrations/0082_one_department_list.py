"""One list of departments (1 of 3): room for the complaints on the company's own departments. 0083 moves the old
complaint departments and every link to them, 0084 drops the old list. Three files, because PostgreSQL can't change a
table in the same transaction that changed its rows."""
import django.db.models.deletion
from django.db import migrations, models


def _link(related_name):
    return models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                             related_name=related_name, to="quality.department")


class Migration(migrations.Migration):
    dependencies = [("quality", "0081_complaint_time_settings")]
    operations = [
        migrations.AddField("department", "takes_complaints",
                            models.BooleanField(default=False, verbose_name="بتستقبل شكاوى العملاء")),
        migrations.AddField("department", "complaint_roles",
                            models.JSONField(blank=True, default=list, verbose_name="مين يوصله إشعار الشكوى")),
        migrations.AddField("complaintresponsible", "new_department", _link("+")),
        migrations.AddField("complaint", "new_department_ref", _link("+")),
    ]
