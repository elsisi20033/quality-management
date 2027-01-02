"""The employees' names show in the legal affairs' «الشهادات الصحية» item, where there is one. Nothing shows until the HR
system's address and key are saved in the settings."""
from django.db import migrations


def start(apps, schema_editor):
    item = apps.get_model("quality", "Item").objects.filter(kind="legal", name="الشهادات الصحية", active=True).first()
    settings = apps.get_model("quality", "HrSettings").objects
    if item and not settings.exists():
        settings.create(item=item)


class Migration(migrations.Migration):
    dependencies = [("quality", "0166_hr_link")]
    operations = [migrations.RunPython(start, migrations.RunPython.noop)]
