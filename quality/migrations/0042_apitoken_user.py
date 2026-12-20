from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


def owners(apps, schema_editor):
    """Keys made before: they see with the permissions of whoever made them (the system admin)."""
    ApiToken = apps.get_model("quality", "ApiToken")
    for t in ApiToken.objects.filter(user__isnull=True, created_by__isnull=False):
        t.user_id = t.created_by_id
        t.save(update_fields=["user"])


class Migration(migrations.Migration):

    dependencies = [
        ("quality", "0041_approval_ops_and_substitutes"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="apitoken",
            name="user",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE,
                                    related_name="api_tokens", to=settings.AUTH_USER_MODEL,
                                    verbose_name="بيشوف بصلاحيات"),
        ),
        migrations.RunPython(owners, migrations.RunPython.noop),
    ]
