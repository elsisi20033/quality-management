"""Starting values of «أوردرات العيش»: the times and their deadlines, the two breads, and who orders and who makes. All of
it is changed afterwards from «الإعدادات › أوردرات العيش» and the jobs' permissions."""
import datetime

from django.db import migrations

# (delivered, deadline, has a fixed schedule). The first two deadlines were asked for; the others are five hours before
ROUNDS = [(6, 1, True), (9, 2, True), (12, 7, True), (15, 10, False), (18, 13, False), (21, 16, False), (0, 19, False)]
BREADS = ["شامي", "حبة كاملة"]

ORDERS, MAKES = ["bread_order.view", "bread_order.edit"], ["bread_make.view"]
# (whoever has all of these, and not this one, starts with those)
START = [
    ({"complaint.capa"}, None, ORDERS),                                       # the branches' managers and assistants
    ({"claim.approve", "complaint.view"}, "supplier_data.view", ORDERS),      # operations
    # production and its chef, who are responsible for the bakery
    ({"claim.edit", "complaint.view", "supplier_data.view"}, "view_all", MAKES),
    ({"claim.approve", "complaint.view", "supplier_data.view"}, "view_all", MAKES),
]


def _rows(apps):
    """The jobs, the people with hand-picked permissions, and the departments' starting permissions."""
    for model in ("Role", "Profile", "Department"):
        for row in apps.get_model("quality", model).objects.all():
            if isinstance(row.caps, list):
                yield row


def _save(row, caps):
    if caps != row.caps:
        row.caps = caps
        row.save(update_fields=["caps"])


def start(apps, schema_editor):
    Round, Bread = apps.get_model("quality", "BakeryRound"), apps.get_model("quality", "BreadType")
    for hour, deadline, fixed in ROUNDS:
        Round.objects.get_or_create(time=datetime.time(hour), defaults={"deadline": datetime.time(deadline), "fixed": fixed})
    for order, name in enumerate(BREADS, 1):
        Bread.objects.get_or_create(name=name, defaults={"order": order})
    for row in _rows(apps):
        have = set(row.caps)
        new = [cap for needs, without, caps in START if needs <= have and without not in have for cap in caps]
        _save(row, row.caps + [cap for cap in dict.fromkeys(new) if cap not in have])


def take_back(apps, schema_editor):
    for row in _rows(apps):
        _save(row, [cap for cap in row.caps if cap not in ORDERS + MAKES])


class Migration(migrations.Migration):

    dependencies = [("quality", "0135_bakery")]

    operations = [migrations.RunPython(start, take_back)]
