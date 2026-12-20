"""Corrective actions closed by a newer visit of the branch, and «يرفض الاعتراض» (operations reject an objection)."""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def grant_counter(apps, schema_editor):
    """The new «يرفض الاعتراض» box of each report starts ticked for the operations jobs (named «…تشغيل…») that
    see that report; anyone else gets it from the permission table."""
    Role = apps.get_model("quality", "Role")
    for role in Role.objects.filter(name__contains="تشغيل"):
        caps = role.caps if isinstance(role.caps, list) else []
        extra = [c[:-len(".view")] + ".counter" for c in caps
                 if c.startswith("report.") and c.endswith(".view") and c[:-len(".view")] + ".counter" not in caps]
        if extra:
            role.caps = caps + extra
            role.save(update_fields=["caps"])


class Migration(migrations.Migration):

    dependencies = [
        ("quality", "0053_substitutes_permission"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="correctiveaction",
            name="countered_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="+",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="correctiveaction",
            name="superseded",
            field=models.CharField(
                blank=True,
                choices=[
                    ("", "—"),
                    ("recurring", "اتكررت في زيارة أحدث"),
                    ("fixed", "اتحلت في زيارة أحدث"),
                ],
                default="",
                max_length=10,
                verbose_name="اتقفل بزيارة أحدث",
            ),
        ),
        migrations.AddField(
            model_name="correctiveaction",
            name="superseded_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="+",
                to="quality.evaluation",
                verbose_name="الزيارة الأحدث",
            ),
        ),
        migrations.RunPython(grant_counter, migrations.RunPython.noop),
    ]
