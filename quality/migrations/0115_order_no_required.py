"""«رقم الأوردر مطلوب» on each order channel of the complaints. It starts ticked on the channels whose orders always
have a number (delivery); the others stay optional. Changed later from «إعدادات الشكاوى › طرق الطلب»."""
from django.db import migrations, models

STARTS_ON = ["Hotline", "Talabat", "Fast", "Website"]


def tick(apps, schema_editor):
    Option = apps.get_model("quality", "ComplaintOption")
    for name in STARTS_ON:
        Option.objects.filter(kind="channel", name__iexact=name).update(needs_order_no=True)


class Migration(migrations.Migration):

    dependencies = [
        ("quality", "0114_full_failed_name"),
    ]

    operations = [
        migrations.AddField(
            model_name="complaintoption",
            name="needs_order_no",
            field=models.BooleanField(default=False, verbose_name="رقم الأوردر مطلوب"),
        ),
        migrations.RunPython(tick, migrations.RunPython.noop),
    ]
