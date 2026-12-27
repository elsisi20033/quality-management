"""The two types of maintenance work the app starts with, and the permission to sort the problems by them: for the jobs of
the maintenance department that answer its claims (the maintenance manager). Others get it from the jobs' page."""
from django.db import migrations

TYPES = ["صيانة إنشائية", "صيانة داخل الفرع"]
NEW = ["maint.view", "maint.edit"]


def start(apps, schema_editor):
    get = lambda name: apps.get_model("quality", name).objects
    for order, name in enumerate(TYPES, 1):
        get("MaintenanceType").create(name=name, order=order)
    settings = get("ClaimSettings").order_by("pk").first()
    if settings is None or settings.department_id is None:
        return
    jobs = list(get("Role").filter(department_id=settings.department_id))
    people = list(get("Profile").exclude(caps=None).filter(role__in=[job.code for job in jobs]))   # with their own permissions
    for row in jobs + people:
        if isinstance(row.caps, list) and "claim_work.edit" in row.caps:
            row.caps = row.caps + [cap for cap in NEW if cap not in row.caps]
            row.save(update_fields=["caps"])


class Migration(migrations.Migration):
    dependencies = [("quality", "0126_maintenance_types")]
    operations = [migrations.RunPython(start, migrations.RunPython.noop)]
