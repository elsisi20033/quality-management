"""The bakery's own checklists, «يومي الفرن» and «أسبوعي الفرن». Until now the bakery was filled in on the production
manager's daily and weekly reports: their items leave the bakery here and stay for the production kitchen. Reports
already saved for the bakery are kept as they are. Only for a company that has those two reports: a new install starts
empty.
The new reports start with the same people, department and rules as the two they replace. All of it is ordinary data
after that, changed from the settings: the items from «الفروع والبنود», who fills them in from the jobs' page."""
from django.db import migrations
from django.db.models import Max

BAKERY = "bakery"
BEFORE, DURING, END, WEEK = "قبل بدء الإنتاج", "أثناء الإنتاج", "نهاية اليوم", "المتابعة الأسبوعية"

DAILY_ITEMS = [
    (BEFORE, "مراجعة خطة الإنتاج وكميات كل فرع وتوزيع الأفراد على العجن والتقسيم والفرن والتغليف."),
    (BEFORE, "التأكد من نظافة الفرن والأسطح والصواني وجاهزية الغاز والكهرباء دون تسريب."),
    (BEFORE, "فحص حالة الدقيق والخميرة والإضافات وتاريخها ورفض غير المطابق."),
    (BEFORE, "التأكد من معايرة الميزان وتصفيره وتجهيز ميزان العجين."),
    (BEFORE, "ضبط حرارة الفرن حسب المنتج وتسجيل القراءة."),
    (BEFORE, "فحص الزي والصحة الشخصية للفريق وإبعاد من لديه أعراض."),
    (BEFORE, "اجتماع 5 دقائق لعرض أولويات اليوم وأوقات التسليم."),
    (DURING, "وزن عينات عجين وخبز كل ساعة ومطابقتها بوزن القطعة المعتمد."),
    (DURING, "متابعة زمن التخمير وحرارة الفرن ومدة الخبز لكل دفعة."),
    (DURING, "مراقبة لون ونضج المنتج وفصل المحروق والمعيب وتسجيله فورا."),
    (DURING, "التأكد من تبريد الخبز قبل التغليف حسب المواصفة."),
    (DURING, "مراجعة التغليف والوسم بالمنتج وتاريخ الإنتاج ورقم الدفعة."),
    (DURING, "متابعة تجهيز طلبية كل فرع وخروجها في موعد التسليم المحدد."),
    (DURING, "ملاحظة أمان الفريق من حروق الفرن والحمل والأرضيات."),
    (END, "مطابقة الإنتاج الفعلي بالخطة وحساب الهالك بالقيمة والنسبة."),
    (END, "مراجعة توقيعات استلام الفروع وتسجيل أي مرتجع بسببه."),
    (END, "إطفاء الفرن وغلق الغاز وتنظيف الفرن والآلات والصواني."),
    (END, "تسجيل الدقيق المستخدم والمتبقي وطلب احتياج الغد من المخزن."),
    (END, "كتابة تقرير تسليم للوردية التالية بأي عطل أو ملاحظة."),
    (END, "إبلاغ مدير المطبخ المركزي بأي انحراف."),
]
WEEKLY_ITEMS = [
    (WEEK, "مراجعة الهالك والمرتجع حسب الفرع والمنتج وخطة التحسين."),
    (WEEK, "فحص عشوائي موثق لأوزان وجودة المنتجات."),
    (WEEK, "مراجعة الصيانة الوقائية للفرن والعجانة والمقسم."),
    (WEEK, "تقييم أداء الفريق وجلسة تغذية راجعة قصيرة."),
]
# (the new report's key, its name, the report it replaces in the bakery, its items)
REPORTS = [
    ("bakeryday", "يومي الفرن", "يومي مدير الإنتاج", DAILY_ITEMS),
    ("bakeryweek", "أسبوعي الفرن", "أسبوعي مدير الإنتاج", WEEKLY_ITEMS),
]


def _next(rows):
    return (rows.aggregate(top=Max("order"))["top"] or 0) + 1


def _copy_permissions(get, old_key, new_key):
    """Whoever may see / fill in ... the old report may do the same with the new one: the jobs, the people with
    permissions of their own, and what a department's new jobs start with."""
    old = f"report.{old_key}."
    for model in ("Role", "Profile", "Department"):
        for row in get(model).all():
            caps = row.caps or []
            new = [f"report.{new_key}." + cap[len(old):] for cap in caps if cap.startswith(old)]
            if new:
                row.caps = caps + new
                row.save(update_fields=["caps"])


def start(apps, schema_editor):
    get = lambda name: apps.get_model("quality", name).objects
    for key, name, replaced_name, items in REPORTS:
        replaced = get("ReportType").filter(name=replaced_name).first()
        if replaced is None or get("ReportType").filter(key=key).exists() or get("ReportType").filter(name=name).exists():
            continue
        get("ReportType").create(key=key, name=name, icon="🥖", mode="checklist", period=replaced.period,
                                 audience=replaced.audience, department=replaced.department, due_time=replaced.due_time,
                                 due_days=replaced.due_days, order=_next(get("ReportType")))
        first = _next(get("Item"))
        for place, (section, text) in enumerate(items):
            item = get("Item").create(kind=key, section=section, name=text, order=first + place)
            get("ItemScope").create(item=item, location_type=BAKERY, max_score=1)
        _copy_permissions(get, replaced.key, key)
        # the old report is no longer done in the bakery; its items stay for the production kitchen
        get("ItemScope").filter(item__kind=replaced.key, location_type=BAKERY).delete()


class Migration(migrations.Migration):
    dependencies = [("quality", "0161_claim_more_items")]
    operations = [migrations.RunPython(start, migrations.RunPython.noop)]
