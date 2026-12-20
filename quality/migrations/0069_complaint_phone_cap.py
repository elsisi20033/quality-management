"""Who sees the customer's number on a complaint: «complaint_phone.view» (everyone else sees stars). It starts on the
call-centre jobs, the branch manager, the delivery manager and the delivery area manager (a «مدير …» job right
under the delivery manager), on hand-picked users in those jobs, and on the call-centre department's starting
permissions. Changed afterwards from the jobs' and users' permissions, like any other box."""
from django.db import migrations

CAP = "complaint_phone.view"
ROLES = ["cs_manager", "cs_supervisor", "cs_feedback", "branch_manager", "delivery_manager"]
CALL_CENTRE = "الكول سنتر"


def _add(row):
    caps = row.caps if isinstance(row.caps, list) else None
    if caps is not None and CAP not in caps:
        row.caps = caps + [CAP]
        row.save(update_fields=["caps"])


def grant(apps, schema_editor):
    Role = apps.get_model("quality", "Role")
    Profile = apps.get_model("quality", "Profile")
    Department = apps.get_model("quality", "Department")
    # the delivery area manager: a manager's job right under the delivery manager
    area = Role.objects.filter(parent__code="delivery_manager", name__startswith="مدير").values_list("code", flat=True)
    codes = ROLES + list(area)
    for row in list(Role.objects.filter(code__in=codes)) + list(Profile.objects.filter(role__in=codes)
                                                                 .exclude(caps=None)):
        _add(row)
    for dept in Department.objects.filter(name=CALL_CENTRE):
        _add(dept)


def take_back(apps, schema_editor):
    for model in ("Role", "Profile", "Department"):
        for row in apps.get_model("quality", model).objects.all():
            if isinstance(row.caps, list) and CAP in row.caps:
                row.caps = [c for c in row.caps if c != CAP]
                row.save(update_fields=["caps"])


class Migration(migrations.Migration):

    dependencies = [("quality", "0068_department_caps")]

    operations = [migrations.RunPython(grant, take_back)]
