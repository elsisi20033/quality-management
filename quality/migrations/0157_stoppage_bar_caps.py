"""The bar of «توقف العمل» starts with everyone who sees the stoppages, each for the places they see. It changes from the
jobs' permissions («شريط توقف العمل»)."""
from django.db import migrations

BAR = "stoppage_bar.view"
SEES = {"stoppage.view", "stoppage_centre.view"}


def _change(apps, change):
    """Write `change(caps)` on every job, department and person that has permissions of their own."""
    for model in ("Role", "Profile", "Department"):
        for row in apps.get_model("quality", model).objects.all():
            new = change(row.caps) if isinstance(row.caps, list) else row.caps
            if new != row.caps:
                row.caps = new
                row.save(update_fields=["caps"])


def start(apps, schema_editor):
    _change(apps, lambda caps: [*caps, BAR] if SEES & set(caps) and BAR not in caps else caps)


def take_back(apps, schema_editor):
    _change(apps, lambda caps: [cap for cap in caps if cap != BAR])


class Migration(migrations.Migration):

    dependencies = [("quality", "0156_stoppage_bar")]

    operations = [migrations.RunPython(start, take_back)]
