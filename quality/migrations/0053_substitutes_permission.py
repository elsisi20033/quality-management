"""«بديل الإجازات» is its own page and permission now (it was on the user's page, behind «المستخدمين — يعدّل»): who
could set substitutes keeps it; it can be given to others too (an operations manager for their team)."""
from django.db import migrations

NEW = ["substitutes.view", "substitutes.edit"]


def grant(apps, schema_editor):
    Role = apps.get_model("quality", "Role")
    Profile = apps.get_model("quality", "Profile")
    for row in list(Role.objects.all()) + list(Profile.objects.exclude(caps=None)):
        caps = row.caps if isinstance(row.caps, list) else None
        if caps and "users.edit" in caps:
            new = caps + [c for c in NEW if c not in caps]
            if new != caps:
                row.caps = new
                row.save(update_fields=["caps"])


class Migration(migrations.Migration):
    dependencies = [("quality", "0052_complaint_defaults")]
    operations = [migrations.RunPython(grant, migrations.RunPython.noop)]
