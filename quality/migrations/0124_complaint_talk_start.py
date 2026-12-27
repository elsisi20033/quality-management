"""Starting values: «complaint_talk.edit» (writing in «المتابعات» of a complaint as the call centre) goes to whoever sets a
complaint's responsibility or calls the customer back. Changed afterwards from the jobs' permissions."""
from django.db import migrations

CAP = "complaint_talk.edit"
WHO_HAS = {"complaint_cause.edit", "complaint_feedback.edit"}


def start(apps, schema_editor):
    # the jobs, and the people with hand-picked permissions
    for model in ("Role", "Profile"):
        for row in apps.get_model("quality", model).objects.all():
            if isinstance(row.caps, list) and CAP not in row.caps and WHO_HAS & set(row.caps):
                row.caps = row.caps + [CAP]
                row.save(update_fields=["caps"])


def take_back(apps, schema_editor):
    for model in ("Role", "Profile"):
        for row in apps.get_model("quality", model).objects.all():
            if isinstance(row.caps, list) and CAP in row.caps:
                row.caps = [c for c in row.caps if c != CAP]
                row.save(update_fields=["caps"])


class Migration(migrations.Migration):

    dependencies = [("quality", "0123_complaint_updates")]

    operations = [migrations.RunPython(start, take_back)]
