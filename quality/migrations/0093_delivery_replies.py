"""«رد الإدارة على الشكوى» starts switched on for الدليفري only; changed afterwards in «إعدادات الشكاوى»."""
from django.db import migrations

DELIVERY = "الدليفري"


def start(apps, schema_editor):
    apps.get_model("quality", "Department").objects.filter(name=DELIVERY).update(replies_complaints=True)


class Migration(migrations.Migration):

    dependencies = [("quality", "0092_complaint_replies")]

    operations = [migrations.RunPython(start, migrations.RunPython.noop)]
