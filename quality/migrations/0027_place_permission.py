from django.db import migrations


def add_geo(apps, schema_editor):
    """Where a report was saved (in the branch, or how far from it) is now a permission («geo»): the quality
    manager job gets it, and so does anyone on that job whose permissions were ticked one by one. The system
    admin always has it."""
    Role = apps.get_model("quality", "Role")
    Profile = apps.get_model("quality", "Profile")
    for r in Role.objects.filter(code="quality_manager"):
        if "geo" not in r.caps:
            r.caps = [*r.caps, "geo"]
            r.save(update_fields=["caps"])
    for p in Profile.objects.filter(role="quality_manager").exclude(caps=None):
        if "geo" not in p.caps:
            p.caps = [*p.caps, "geo"]
            p.save(update_fields=["caps"])


class Migration(migrations.Migration):

    dependencies = [
        ("quality", "0026_evaluation_night"),
    ]

    operations = [migrations.RunPython(add_geo, migrations.RunPython.noop)]
