"""Starting values: «complaint_cause.edit» (who a complaint's problem is on, and its root cause) goes to the
call-centre manager and supervisors, and the food-safety types get their note for the call centre. Both are changed
afterwards from the jobs' permissions and «إعدادات الشكاوى»."""
from django.db import migrations

CAP = "complaint_cause.edit"
ROLES = ["cs_manager", "cs_supervisor"]
NOTE = "سلامة غذاء: لازم توضّح للعميل إن المنتج ده لازم يرجع تاني."


def start(apps, schema_editor):
    Role, Profile = apps.get_model("quality", "Role"), apps.get_model("quality", "Profile")
    # the jobs, and the people in them with hand-picked permissions
    for row in [*Role.objects.filter(code__in=ROLES), *Profile.objects.filter(role__in=ROLES).exclude(caps=None)]:
        if isinstance(row.caps, list) and CAP not in row.caps:
            row.caps = row.caps + [CAP]
            row.save(update_fields=["caps"])
    apps.get_model("quality", "ComplaintType").objects.filter(safety_pool=True, staff_note="").update(staff_note=NOTE)


def take_back(apps, schema_editor):
    for model in ("Role", "Profile"):
        for row in apps.get_model("quality", model).objects.all():
            if isinstance(row.caps, list) and CAP in row.caps:
                row.caps = [c for c in row.caps if c != CAP]
                row.save(update_fields=["caps"])


class Migration(migrations.Migration):

    dependencies = [("quality", "0090_complaint_responsibility")]

    operations = [migrations.RunPython(start, take_back)]
