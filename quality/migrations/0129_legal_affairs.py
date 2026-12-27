"""Legal affairs («الشؤون القانونية»): the department, its job, and its weekly checklist of every branch's licences and
papers. Only for a company already working on the app (one with branches): a new install starts empty.
All of it is ordinary data after that, changed from the settings: the items and their wording from «الفروع والبنود», who
fills it in and sees it from the jobs' page."""
from django.db import migrations
from django.db.models import Max

KEY = "legal"
DEPARTMENT = "الشؤون القانونية"
JOB = "مسؤول الشؤون القانونية"
REPORT = "أسبوعي الشؤون القانونية"
LICENCES, SAFETY = "التراخيص والمستندات", "السلامة"
THERE = "متاح / غير متاح"
OPTIONS = [{"value": 1, "label": "متاح", "problem": False}, {"value": 0, "label": "غير متاح", "problem": True}]

# (section, item, rated «متاح / غير متاح»; otherwise «تم / لم يتم»)
ITEMS = [
    (LICENCES, "رخصة النشاط", True),
    (LICENCES, "السجل التجاري", True),
    (LICENCES, "البطاقة الضريبية", True),
    (LICENCES, "عقد البيئة", True),
    (LICENCES, "الشهادات الصحية", True),
    (LICENCES, "شهادة القيمة المضافة", True),
    (LICENCES, "شهادة الحماية المدنية", True),
    (LICENCES, "رخصة الإعلانات (اليافطة)", True),
    (SAFETY, "التشيك على طفايات الحريق", False),
]
PLACES = ["sales", "production", "warehouse", "bakery"]
SEE = f"report.{KEY}.view"
# the job sees every branch, fills in this report and nothing else
JOB_CAPS = ["view_all", SEE, f"report.{KEY}.edit", "analysis.view", "export.view"]


def _next(rows):
    return (rows.aggregate(top=Max("order"))["top"] or 0) + 1


def start(apps, schema_editor):
    get = lambda name: apps.get_model("quality", name).objects
    if not get("Branch").exists() or get("ReportType").filter(key=KEY).exists():
        return
    department, _ = get("Department").get_or_create(name=DEPARTMENT, defaults={
        "icon": "⚖️", "help": "تراخيص الفروع ومستنداتها", "order": _next(get("Department")), "caps": JOB_CAPS})
    get("Role").get_or_create(name=JOB, defaults={
        "code": "legal", "help": "بيراجع تراخيص ومستندات كل الفروع كل أسبوع", "caps": JOB_CAPS, "home": "entry",
        "parent": get("Role").filter(code="admin").first(), "order": _next(get("Role")), "department": department})
    get("ReportType").create(key=KEY, name=REPORT, icon="⚖️", mode="checklist", period="week", audience="branch",
                             order=_next(get("ReportType")), department=department)
    scale, _ = get("RatingScale").get_or_create(name=THERE, defaults={
        "options": OPTIONS, "order": _next(get("RatingScale"))})
    first = _next(get("Item"))
    for place, (section, name, there) in enumerate(ITEMS):
        item = get("Item").create(kind=KEY, section=section, name=name, order=first + place,
                                  scale=scale if there else None)
        for location in PLACES:
            get("ItemScope").create(item=item, location_type=location, max_score=1)
    # the top management («الإدارة (عرض فقط)») sees it, as it sees the other departments' reports
    viewer = get("Role").filter(code="viewer").first()
    if viewer is not None and SEE not in viewer.caps:
        viewer.caps = viewer.caps + [SEE]
        viewer.save(update_fields=["caps"])


class Migration(migrations.Migration):
    dependencies = [("quality", "0128_complaint_repeat_times")]
    operations = [migrations.RunPython(start, migrations.RunPython.noop)]
