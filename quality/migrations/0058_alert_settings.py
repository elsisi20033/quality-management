"""One settings table for every alert of the app (AlertSetting, see quality/alerts/): the complaints' alert settings
saved in ComplaintAlertSettings move to it as «complaints.<code>» rows."""

from django.db import migrations, models


def move_complaint_alerts(apps, schema_editor):
    Old, New = apps.get_model("quality", "ComplaintAlertSettings"), apps.get_model("quality", "AlertSetting")
    for row in Old.objects.all():
        for code, s in (row.alerts or {}).items():
            New.objects.update_or_create(key=f"complaints.{code}", defaults={
                "on": s.get("on", True), "to": s.get("to"), "text": s.get("text", "")})


class Migration(migrations.Migration):

    dependencies = [
        ("quality", "0057_complaint_alert_settings"),
    ]

    operations = [
        migrations.CreateModel(
            name="AlertSetting",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("key", models.CharField(max_length=60, unique=True)),
                ("on", models.BooleanField(default=True, verbose_name="التنبيه شغال")),
                (
                    "to",
                    models.JSONField(blank=True, null=True, verbose_name="مين يوصله"),
                ),
                (
                    "text",
                    models.CharField(
                        blank=True, max_length=300, verbose_name="نص التنبيه"
                    ),
                ),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "verbose_name": "إعداد تنبيه",
                "verbose_name_plural": "إعدادات التنبيهات",
            },
        ),
        migrations.RunPython(move_complaint_alerts, migrations.RunPython.noop),
        migrations.DeleteModel(
            name="ComplaintAlertSettings",
        ),
    ]
