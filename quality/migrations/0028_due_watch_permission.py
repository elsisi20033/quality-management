from django.db import migrations

JOBS = ("inspector", "quality_manager")


def add_due_watch(apps, schema_editor):
    """«الفروع اللي لسه معملتش» becomes a permission: supervisors and the quality manager get it by default (the
    system admin has every permission), and so does anyone on those jobs whose permissions were ticked one by one."""
    Role = apps.get_model("quality", "Role")
    Profile = apps.get_model("quality", "Profile")
    for role in Role.objects.filter(code__in=JOBS):
        if "due_watch" not in role.caps:
            role.caps = list(role.caps) + ["due_watch"]
            role.save(update_fields=["caps"])
    for p in Profile.objects.filter(role__in=JOBS, caps__isnull=False):
        if "due_watch" not in p.caps:
            p.caps = list(p.caps) + ["due_watch"]
            p.save(update_fields=["caps"])


class Migration(migrations.Migration):

    dependencies = [
        ("quality", "0027_place_permission"),
    ]

    operations = [migrations.RunPython(add_due_watch, migrations.RunPython.noop)]
