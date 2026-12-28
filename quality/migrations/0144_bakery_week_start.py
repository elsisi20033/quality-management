"""The branches' weekly bread tables, as the company sent them on 2026-12-28. A branch somebody already gave quantities keeps
its own, on every day of the week. Changed afterwards from «الإعدادات › أوردرات العيش › الجدول الثابت»."""
import datetime

from django.db import migrations

SATURDAY, WEEK = 5, [5, 6, 0, 1, 2, 3, 4]   # Saturday to Friday, as Python counts the days (Monday = 0)
SHAMI, FINO, WHOLE = "شامي", "فينو", "حبة كاملة"
MOST = 5000   # the biggest quantity below is 3200, more than the first limit of a cell (2000)

# branch → bread → hour of the order → Saturday … Friday
TABLES = {
    "طلخا": {
        SHAMI: {6: [600, 700, 700, 700, 700, 700, 500],
                9: [1600, 1700, 1700, 1700, 1700, 1700, 1600],
                12: [1400, 1400, 1400, 1500, 1700, 1700, 1200]},
        FINO: {9: [20, 30, 30, 30, 40, 40, 30], 12: [20, 20, 20, 20, 25, 25, 15]},
        WHOLE: {9: [100, 150, 150, 150, 150, 150, 75], 12: [75, 100, 100, 100, 100, 100, 50]},
    },
    "الجمهورية": {
        SHAMI: {6: [700] * 7,
                9: [2100, 2100, 1900, 2100, 2100, 1900, 1500],
                12: [1500, 1500, 1500, 1500, 1500, 1500, 1100]},
        WHOLE: {9: [150, 150, 150, 150, 150, 150, 100], 12: [100, 100, 100, 100, 100, 100, 50]},
    },
    "السويس": {
        SHAMI: {6: [1100, 1100, 1100, 1100, 1100, 1100, 1000],
                9: [2800, 2900, 2900, 2900, 3200, 3200, 2800],
                12: [1400, 1400, 1400, 1400, 1400, 1400, 1500]},
    },
    "الجامعة": {
        SHAMI: {6: [700, 700, 700, 700, 700, 700, 800],
                9: [2400, 2300, 2500, 2500, 2500, 2400, 2200],
                12: [1700, 1600, 1600, 1600, 1600, 1700, 1600]},
        FINO: {9: [50] * 7, 12: [20] * 7},
    },
}


def _every_day(Standing):
    """The quantities written before the days were apart were for every day."""
    for row in Standing.objects.filter(weekday=SATURDAY, quantity__gt=0):
        for day in WEEK[1:]:
            Standing.objects.get_or_create(round_id=row.round_id, branch_id=row.branch_id, bread_id=row.bread_id,
                                           weekday=day, defaults={"quantity": row.quantity})


def _breads(Bread):
    """{name here: the bread}, adding «فينو» between the other two."""
    if not Bread.objects.filter(name__contains=FINO).exists():
        Bread.objects.filter(name=WHOLE, order=2).update(order=3)
        Bread.objects.create(name=FINO, order=2)
    return {name: Bread.objects.filter(name__contains=name).first() for name in (SHAMI, FINO, WHOLE)}


def start(apps, schema_editor):
    def model(name):
        return apps.get_model("quality", name)

    Standing = model("BreadStanding")
    _every_day(Standing)
    branches = [branch for branch in model("Branch").objects.filter(name__in=TABLES, type="sales")
                if not Standing.objects.filter(branch=branch, quantity__gt=0).exists()]
    if not branches:
        return
    model("BakerySettings").objects.filter(most__lt=MOST).update(most=MOST)
    breads, rounds = _breads(model("BreadType")), {r.time: r for r in model("BakeryRound").objects.all()}
    for branch in branches:
        for name, by_hour in TABLES[branch.name].items():
            for hour, week in by_hour.items():
                bread, bakery_round = breads[name], rounds.get(datetime.time(hour))
                if bread and bakery_round:
                    for day, quantity in zip(WEEK, week, strict=True):
                        Standing.objects.update_or_create(round=bakery_round, branch=branch, bread=bread, weekday=day,
                                                          defaults={"quantity": quantity})


class Migration(migrations.Migration):

    dependencies = [("quality", "0143_bakery_week")]

    operations = [migrations.RunPython(start, migrations.RunPython.noop)]
