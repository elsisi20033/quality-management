"""Who fills a report in / approves it / writes its corrective action now lives in the permission matrix (0029)."""
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("quality", "0029_permission_matrix"),
    ]

    operations = [
        migrations.RemoveField(model_name="reporttype", name="fill_by"),
        migrations.RemoveField(model_name="reporttype", name="fill_roles"),
        migrations.RemoveField(model_name="approvalpolicy", name="approver_roles"),
        migrations.RemoveField(model_name="approvalpolicy", name="capa_roles"),
    ]
