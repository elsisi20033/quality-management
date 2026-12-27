"""Starting values of «المنتجات الخلصانة»: who reports, who gets the bar and who changes the products. Changed afterwards
from the jobs' permissions."""
from django.db import migrations

# whoever has all of these … starts with those
START = [
    ({"complaint.capa"}, ["stockout.view", "stockout.edit"]),                                   # the branch's managers
    ({"claim.approve", "complaint.view"}, ["stockout.view", "stockout.edit", "stockout.delete"]),   # operations
    ({"complaint.edit"}, ["stockout.view", "stockout_bar.view"]),                               # the call centre
    ({"view_all", "complaint.view"}, ["stockout.view"]),
    ({"complaint_data.edit"}, ["stockout.view", "stockout_settings.edit"]),
]
OURS = {cap for _, caps in START for cap in caps}


def _rows(apps):
    """The jobs, the people with hand-picked permissions, and the departments' starting permissions."""
    for model in ("Role", "Profile", "Department"):
        for row in apps.get_model("quality", model).objects.all():
            if isinstance(row.caps, list):
                yield row


def _save(row, caps):
    if caps != row.caps:
        row.caps = caps
        row.save(update_fields=["caps"])


def start(apps, schema_editor):
    for row in _rows(apps):
        new = [cap for needs, caps in START if needs <= set(row.caps) for cap in caps]
        _save(row, row.caps + [cap for cap in dict.fromkeys(new) if cap not in row.caps])


def take_back(apps, schema_editor):
    for row in _rows(apps):
        _save(row, [cap for cap in row.caps if cap not in OURS])


class Migration(migrations.Migration):

    dependencies = [("quality", "0129_stockouts")]

    operations = [migrations.RunPython(start, take_back)]
