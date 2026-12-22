"""Who gets a copy of each approval alert, in one place (2 of 2): `rejects_to` is now in the alert's settings (0085)."""
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("quality", "0085_alert_copies")]
    operations = [migrations.RemoveField("approvalpolicy", "rejects_to")]
