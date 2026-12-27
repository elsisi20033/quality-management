"""What «المحاضر» starts with: the penalties and endings a ruling may have (changed later from «الإعدادات › المحاضر»), and
who opens it: the legal affairs job records them, and the top management sees them. Others get it from the jobs' page."""
from django.db import migrations

PERIOD = "يوم، أسبوع، شهر، سنة"
# (name, units, may be open with no fixed period)
PENALTIES = [
    ("الغرامة", "جنيه", False),
    ("الغلق", PERIOD, True),
    ("المصادرة", "كيلو، كمية، جنيه", False),
    ("المصاريف", "جنيه", False),
    ("النشر في جريدة رسمية", "جنيه", False),
    ("الحبس", PERIOD, False),
]
ENDINGS = ["البراءة", "إيقاف العقوبة"]
FULL = ["legal.view", "legal.edit", "legal.delete"]


def _give(row, caps):
    row.caps = row.caps + [cap for cap in caps if cap not in row.caps]
    row.save(update_fields=["caps"])


def start(apps, schema_editor):
    get = lambda name: apps.get_model("quality", name).objects
    for order, (name, units, may_be_open) in enumerate(PENALTIES, 1):
        get("LegalPenalty").get_or_create(name=name, defaults={"units": units, "may_be_open": may_be_open, "order": order})
    for order, name in enumerate(ENDINGS, 1):
        get("LegalEnding").get_or_create(name=name, defaults={"order": order})
    for job in get("Role").filter(code="legal"):
        _give(job, FULL)
        if job.department:
            _give(job.department, FULL)   # what a new job in the department starts with
    for job in get("Role").filter(code="viewer"):
        _give(job, ["legal.view"])


class Migration(migrations.Migration):
    dependencies = [("quality", "0130_legal_cases")]
    operations = [migrations.RunPython(start, migrations.RunPython.noop)]
