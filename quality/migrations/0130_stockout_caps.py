"""Starting values of «المنتجات الخلصانة»: as a trial, only the delivery manager and the delivery area manager (a «مدير …»
job right under them) report, and the call centre sees the bar. Everybody else, the branches included, is given it later
from the jobs' permissions."""
from django.db import migrations

MANAGER = "delivery_manager"
REPORTS = ["stockout.view", "stockout.edit"]
CALL_CENTRE = ["cs_manager", "cs_supervisor", "cs_feedback"]
SEES = ["stockout.view", "stockout_bar.view"]


def _with_caps(rows):
    return [row for row in rows if isinstance(row.caps, list)]   # None: a person who has just their job's permissions


def _save(row, caps):
    if caps != row.caps:
        row.caps = caps
        row.save(update_fields=["caps"])


def start(apps, schema_editor):
    Role, Profile = apps.get_model("quality", "Role"), apps.get_model("quality", "Profile")
    area = Role.objects.filter(parent__code=MANAGER, name__startswith="مدير").values_list("code", flat=True)
    for codes, caps in (([MANAGER, *area], REPORTS), (CALL_CENTRE, SEES)):
        for row in _with_caps([*Role.objects.filter(code__in=codes), *Profile.objects.filter(role__in=codes)]):
            _save(row, row.caps + [cap for cap in caps if cap not in row.caps])


def take_back(apps, schema_editor):
    for model in ("Role", "Profile", "Department"):
        for row in _with_caps(apps.get_model("quality", model).objects.all()):
            _save(row, [cap for cap in row.caps if not cap.startswith("stockout")])


class Migration(migrations.Migration):

    dependencies = [("quality", "0129_stockouts")]

    operations = [migrations.RunPython(start, take_back)]
