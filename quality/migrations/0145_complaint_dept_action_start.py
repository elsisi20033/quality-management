"""Only سلامة الغذاء still asks the department responsible for a corrective action. On every other complaint the action
is cancelled: what was asked or written stays in the database, but isn't waited for or shown any more. Changed
afterwards per type from «إعدادات الشكاوى › المشاكل والأسباب»."""
from django.db import migrations
from django.db.models import Q


def start(apps, schema_editor):
    Type, Complaint = apps.get_model("quality", "ComplaintType"), apps.get_model("quality", "Complaint")
    Alert = apps.get_model("quality", "AlertSetting")
    food = Type.objects.filter(safety_pool=True)
    names = list(food.values_list("name", flat=True))
    food.update(asks_dept_action=True)
    # by its type as well: the complaints brought from the sheet aren't marked `safety`
    Complaint.objects.filter(Q(safety=True) | Q(type__in=names)).update(dept_action_required=True)
    # the new alert (told, no action asked) goes to the people chosen for the old one, or stays off with it
    old = Alert.objects.filter(key="complaints.dept_asked").first()
    if old:
        Alert.objects.get_or_create(key="complaints.dept_told", defaults={"on": old.on, "to": old.to})


class Migration(migrations.Migration):

    dependencies = [
        ("quality", "0144_complaint_dept_action_by_type"),
    ]

    operations = [migrations.RunPython(start, migrations.RunPython.noop)]
