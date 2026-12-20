from django.db import migrations


def add_shift(apps, schema_editor):
    """Supervisors (the «inspector» job) get the shift bar; so does anyone on that job whose permissions were
    ticked one by one and who evaluates."""
    Role = apps.get_model("quality", "Role")
    Profile = apps.get_model("quality", "Profile")
    for role in Role.objects.filter(code="inspector"):
        if "shift" not in role.caps:
            role.caps = list(role.caps) + ["shift"]
            role.save(update_fields=["caps"])
    for p in Profile.objects.filter(role="inspector", caps__isnull=False):
        if "evaluate" in p.caps and "shift" not in p.caps:
            p.caps = list(p.caps) + ["shift"]
            p.save(update_fields=["caps"])


class Migration(migrations.Migration):

    dependencies = [
        ("quality", "0017_shifts_and_locations"),
    ]

    operations = [migrations.RunPython(add_shift, migrations.RunPython.noop)]
