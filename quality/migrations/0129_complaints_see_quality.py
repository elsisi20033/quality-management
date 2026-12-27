"""Whoever sees the complaints sees the quality reports too («التقييمات»: view only, their own branches): the visit's page
shows the branch's complaints next to the items they are about. Changed afterwards from the jobs' permissions."""
from django.db import migrations

COMPLAINTS = {"complaint.view", "complaint.edit"}   # «يعدّل» gives «يشوف» (permissions/roles.py, with_view)
QUALITY = "report.quality.view"


def start(apps, schema_editor):
    # the jobs, the people with hand-picked permissions, and the departments' starting permissions
    for model in ("Role", "Profile", "Department"):
        for row in apps.get_model("quality", model).objects.all():
            caps = row.caps if isinstance(row.caps, list) else []
            if COMPLAINTS & set(caps) and QUALITY not in caps:
                row.caps = caps + [QUALITY]
                row.save(update_fields=["caps"])


class Migration(migrations.Migration):

    dependencies = [("quality", "0128_complaint_repeat_times")]

    # going back leaves the box ticked: by then it can't be told from one ticked by hand
    operations = [migrations.RunPython(start, migrations.RunPython.noop)]
