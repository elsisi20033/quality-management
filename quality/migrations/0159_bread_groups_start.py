"""The starting groups of breads, the Venezia order that goes to the store, and who writes the fixed schedule. Changed
afterwards from «الإعدادات › أوردرات العيش» and the jobs' permissions."""
import datetime

from django.db import migrations

VENEZIA, FINO, OURS = GROUPS = ["فينيسيا", "فينو بلدي", "من إنتاجنا"]
STARTS = [("كيزر", VENEZIA), ("كايزر", VENEZIA), ("باج", VENEZIA), ("فينو", FINO)]   # the bread's name starts with → its group

SCHEDULE, SETTINGS, STORE = "bread_schedule.edit", "bakery_settings.edit", "bread_store.view"


def group_of(name):
    return next((group for start, group in STARTS if name.startswith(start)), OURS)


def new_caps(caps, job):
    """The permissions with the new ones added: the operations and the production write the schedule, the production sets the
    orders up, and the stores' jobs see what the store sends."""
    add = []
    if {"bread_order.edit", "bread_make.view"} & set(caps):
        add.append(SCHEDULE)
    if "bread_make.view" in caps:
        add.append(SETTINGS)
    if "مخزن" in job or "مخازن" in job:
        add.append(STORE)
    return caps + [cap for cap in add if cap not in caps]


def _give_permissions(model):
    jobs = {role.code: role.name for role in model("Role").objects.all()}
    rows = [(role, role.name) for role in model("Role").objects.all()]
    rows += [(person, jobs.get(person.role, "")) for person in model("Profile").objects.exclude(caps=None)]
    rows += [(department, "") for department in model("Department").objects.all()]
    for row, job in rows:
        if isinstance(row.caps, list) and new_caps(row.caps, job) != row.caps:
            row.caps = new_caps(row.caps, job)
            row.save(update_fields=["caps"])


def start(apps, schema_editor):
    def model(name):
        return apps.get_model("quality", name)

    _give_permissions(model)
    if not model("Branch").objects.filter(type="sales").exists():
        return   # a new app: its groups and orders are added from the settings
    groups = {name: model("BreadGroup").objects.get_or_create(name=name, defaults={"order": order})[0]
              for order, name in enumerate(GROUPS, 1)}
    Bread, Round = model("BreadType"), model("BakeryRound")
    if not any(group_of(bread.name) == VENEZIA for bread in Bread.objects.all()):
        for order, name in enumerate(["كايزر", "باجت"], 1):
            Bread.objects.create(name=name, order=order)
    for bread in Bread.objects.filter(group=None):
        bread.group = groups[group_of(bread.name)]
        bread.save(update_fields=["group"])
    for bakery_round in Round.objects.all():
        bakery_round.groups.set([groups[FINO], groups[OURS]])
    # asked for until 4 in the afternoon, delivered by 12 the next day; it shows from the last one's deadline on
    venezia = Round.objects.create(name="الفينيسيا", time=datetime.time(12), deadline=datetime.time(16), to_store=True,
                                   opens_hours=44)
    venezia.groups.set([groups[VENEZIA]])


class Migration(migrations.Migration):

    dependencies = [("quality", "0158_bread_groups")]

    operations = [migrations.RunPython(start, migrations.RunPython.noop)]
