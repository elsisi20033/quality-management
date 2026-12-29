"""Starting values of «توقف العمل»: a list of reasons, and who works on it. The branch managers, their assistants and the
managers above them write their branches' stoppages; the call centre's managers and supervisors write the branches' and
the call centre's; the delivery managers write the branches'; the management reads. All of it changes from the jobs'
permissions and the settings page."""
from django.db import migrations

REASONS = ["قطع كهرباء", "قطع نت", "عطل في السيستم", "عطل في التليفونات", "عطل في المعدات", "قطع مية أو غاز", "صيانة",
           "نقص عمالة", "ضغط أوردرات", "قرار من جهة حكومية"]
OTHER = "سبب تاني"   # needs the details written

BRANCHES = ["stoppage.view", "stoppage.edit"]
CENTRE = ["stoppage_centre.view", "stoppage_centre.edit"]
READS = ["stoppage.view", "stoppage_centre.view"]


def above(Role, code):
    """The jobs above this one in the chart, without the system admin."""
    parents = dict(Role.objects.values_list("code", "parent__code"))
    found, boss = [], parents.get(code)
    while boss and boss != "admin" and boss not in found:
        found.append(boss)
        boss = parents.get(boss)
    return found


def give(apps, codes, caps):
    """Add `caps` to these jobs, and to their people who have permissions of their own (None: just their job's)."""
    Role, Profile = apps.get_model("quality", "Role"), apps.get_model("quality", "Profile")
    for row in [*Role.objects.filter(code__in=codes), *Profile.objects.filter(role__in=codes)]:
        new = [cap for cap in caps if isinstance(row.caps, list) and cap not in row.caps]
        if new:
            row.caps = row.caps + new
            row.save(update_fields=["caps"])


def start(apps, schema_editor):
    Reason, Role = apps.get_model("quality", "StoppageReason"), apps.get_model("quality", "Role")
    for order, name in enumerate([*REASONS, OTHER], 1):
        Reason.objects.get_or_create(name=name, defaults={"order": order, "needs_note": name == OTHER})
    assistants = Role.objects.filter(name__startswith="مساعد مدير فرع").values_list("code", flat=True)
    give(apps, ["branch_manager", *assistants, *above(Role, "branch_manager")], BRANCHES)
    delivery_areas = Role.objects.filter(parent__code="delivery_manager", name__startswith="مدير")
    give(apps, ["delivery_manager", *delivery_areas.values_list("code", flat=True)], BRANCHES)
    give(apps, ["cs_manager", "cs_supervisor"], BRANCHES + CENTRE)
    give(apps, ["cs_manager"], ["stoppage.delete", "stoppage_centre.delete", "stoppage_settings.edit"])
    give(apps, ["cs_feedback", "viewer"], READS)


def take_back(apps, schema_editor):
    for model in ("Role", "Profile", "Department"):
        for row in apps.get_model("quality", model).objects.all():
            if isinstance(row.caps, list) and any(cap.startswith("stoppage") for cap in row.caps):
                row.caps = [cap for cap in row.caps if not cap.startswith("stoppage")]
                row.save(update_fields=["caps"])


class Migration(migrations.Migration):

    dependencies = [("quality", "0153_stoppages")]

    operations = [migrations.RunPython(start, take_back)]
