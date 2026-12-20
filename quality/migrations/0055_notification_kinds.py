"""Each notification has a kind, and each person picks the kinds that reach the phone (push_kinds.py)."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("quality", "0054_capa_newer_visit_and_counter"),
    ]

    operations = [
        migrations.AddField(
            model_name="notification",
            name="kind",
            field=models.CharField(blank=True, default="", max_length=20),
        ),
        migrations.AddField(
            model_name="profile",
            name="push_off",
            field=models.JSONField(
                blank=True, default=list, verbose_name="إشعارات مقفولة على الموبايل"
            ),
        ),
    ]
