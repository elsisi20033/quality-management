"""Claims («البلاغات»): the quality team decides which item a claim affects and who its score counts on. The permission
starts with everyone who sees the claims and writes quality reports (the supervisors and their manager)."""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def start(apps, schema_editor):
    rows = [*apps.get_model("quality", "Role").objects.all(),
            *apps.get_model("quality", "Profile").objects.exclude(caps=None)]   # permissions picked by hand
    for row in rows:
        if {"claim.view", "report.quality.edit"} <= set(row.caps) and "claim_charge.edit" not in row.caps:
            row.caps = [*row.caps, "claim_charge.edit"]
            row.save(update_fields=["caps"])


class Migration(migrations.Migration):

    dependencies = [
        ("quality", "0100_capa_follow_branches_only"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="claim",
            name="charge",
            field=models.CharField(
                blank=True,
                choices=[("branch", "الفرع"), ("dept", "إدارة")],
                max_length=6,
                verbose_name="يتحمّل على",
            ),
        ),
        migrations.AddField(
            model_name="claim",
            name="charge_dept",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="+",
                to="quality.department",
                verbose_name="الإدارة المتحمّلة",
            ),
        ),
        migrations.AddField(
            model_name="claim",
            name="charged_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="claim",
            name="charged_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="+",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="claimsettings",
            name="quality_decides",
            field=models.BooleanField(
                default=True,
                help_text="أول ما البلاغ يوصل للإدارة، تيم الجودة ومديرهم بيتبلّغوا يحددوا البند المتأثر ويتحمّل على مين. لو مقفول، اللي بيفتح البلاغ بيختار البند.",
                verbose_name="الجودة هي اللي بتحدد البند والتحميل",
            ),
        ),
        migrations.RunPython(start, migrations.RunPython.noop),
    ]
