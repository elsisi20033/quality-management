"""The head chef's («الشيف العمومي») two checklists: a daily one (before, during and at the end of the day's work) and a
weekly one. Only where that job exists: a new install starts empty.
All of it is ordinary data after that, changed from the settings: the items, their wording and how often each report is
done from «الفروع والبنود», who fills it in and sees it from the jobs' page."""
from django.db import migrations
from django.db.models import Max

JOB = "الشيف العمومي"
BEFORE, DURING, END = "قبل بدء التشغيل", "أثناء التشغيل", "نهاية اليوم"
WEEK = "المتابعة الأسبوعية"

DAILY_ITEMS = [
    (BEFORE, "مراجعة خطة التشغيل والإنتاج اليومية مع مديري الفروع والشيفات المسؤولين وتحديد أولويات اليوم."),
    (BEFORE, "التأكد من جاهزية المطابخ ومناطق التحضير والمعدات والأدوات قبل بدء التشغيل."),
    (BEFORE, "مراجعة توافر الخامات الأساسية ومطابقتها للمواصفات والكميات المطلوبة بالتنسيق مع المشتريات والمخازن."),
    (BEFORE, "التأكد من تطبيق الوصفات القياسية والجرامات المعتمدة وتوافر بطاقات الوصفات في أماكن العمل."),
    (BEFORE, "مراجعة درجات حرارة الثلاجات والفريزرات وسلامة التخزين وفصل النيئ عن المطهو."),
    (BEFORE, "التأكد من نظافة العاملين والزي الرسمي والصحة الشخصية والالتزام بإجراءات سلامة الغذاء."),
    (BEFORE, "توزيع العمالة على المحطات حسب حجم التشغيل ومهارات العاملين والتأكد من وضوح المسؤوليات."),
    (BEFORE, "عقد اجتماع سريع مع فريق المطبخ لتوضيح المستهدفات وملاحظات الجودة والسلامة."),
    (DURING, "متابعة أداء المطابخ والفروع والتأكد من الالتزام بمعايير التحضير والطهي والتقديم المعتمدة."),
    (DURING, "فحص عينات عشوائية من الأطباق من حيث الطعم والحرارة والوزن والشكل وحجم الحصة."),
    (DURING, "التأكد من الالتزام بأزمنة التحضير والتجهيز وخروج الطلبات وفق معايير الخدمة."),
    (DURING, "متابعة تطبيق قواعد النظافة والتطهير ومنع التلوث التبادلي أثناء تداول الأغذية."),
    (DURING, "التدخل لمعالجة شكاوى الجودة أو المرتجعات المتكررة وتحديد السبب والإجراء التصحيحي."),
    (DURING, "متابعة الهالك وسوء الاستخدام والانحراف عن الجرامات والوصفات وإبلاغ المسؤولين."),
    (DURING, "التنسيق مع التشغيل والمخازن والمشتريات لمعالجة نقص الخامات أو تعطل المعدات دون التأثير على الجودة."),
    (DURING, "متابعة التزام الشيفات ورؤساء الأقسام بتوزيع المهام والانضباط وسلامة بيئة العمل."),
    (END, "مراجعة ملخص التشغيل والإنتاج والمبيعات والمرتجعات والملاحظات الواردة من الفروع."),
    (END, "مراجعة الهالك اليومي وأسبابه واتخاذ إجراء فوري لمنع تكراره."),
    (END, "التأكد من حفظ وتغطية وترميز المواد الغذائية وفق نظام التخزين المعتمد وتطبيق FIFO/FEFO."),
    (END, "التأكد من إغلاق أعمال التنظيف والتطهير وإيقاف المعدات وتأمين مصادر الطاقة حسب تعليمات السلامة."),
    (END, "تسجيل الأعطال والاحتياجات والصيانة المطلوبة ومتابعة تصعيدها للجهة المختصة."),
    (END, "إعداد ملاحظات وتسليمات واضحة لليوم التالي وتحديد البنود التي تحتاج إلى متابعة."),
]
WEEKLY_ITEMS = [
    (WEEK, "تنفيذ زيارات تفتيش دورية للمطابخ والفروع وتوثيق مستوى الالتزام بمعايير الجودة وسلامة الغذاء."),
    (WEEK, "تحليل تقارير الهالك والمرتجعات والشكاوى حسب الفرع والصنف ووضع خطط تحسين قابلة للقياس."),
    (WEEK, "مراجعة تكلفة الوصفات ونسب الاستخدام والـ Yield ومقارنة الاستهلاك الفعلي بالمعياري."),
    (WEEK, "مراجعة أداء الشيفات ورؤساء الأقسام وتحديد فجوات المهارة والاحتياجات التدريبية."),
    (WEEK, "متابعة تنفيذ التدريب العملي على الوصفات القياسية وطرق التحضير والطهي والتخزين."),
    (WEEK, "مراجعة صلاحية المنيو من الناحية الفنية وإمكانية التنفيذ وثبات الجودة بالتنسيق مع الإدارة المختصة."),
    (WEEK, "اقتراح تطوير الأصناف أو طرق التشغيل بما يرفع الجودة ويخفض التكلفة دون الإخلال بمواصفات المنتج."),
    (WEEK, "إعداد تقرير دوري للإدارة يتضمن مؤشرات الأداء والانحرافات والإجراءات التصحيحية والمسؤوليات "
           "ومواعيد التنفيذ."),
]
# (key, name, how often, items)
REPORTS = [
    ("chef_daily", "يومي الشيف العمومي", "day", DAILY_ITEMS),
    ("chef_weekly", "أسبوعي الشيف العمومي", "week", WEEKLY_ITEMS),
]
PLACES = ["sales", "production", "bakery"]   # the kitchens he follows; not the warehouse


def _next(rows):
    return (rows.aggregate(top=Max("order"))["top"] or 0) + 1


def _allow(role, *caps):
    """Ticks the boxes `caps` for the job `role` (none = no such job)."""
    if role is None:
        return
    role.caps = role.caps + [cap for cap in caps if cap not in role.caps]
    role.save(update_fields=["caps"])


def _add_report(get, chef, key, name, period, items):
    # seen by its author and the managers above them, as the production manager's reports
    get("ReportType").create(key=key, name=name, icon="👨‍🍳", mode="checklist", period=period, audience="chain",
                             order=_next(get("ReportType")), department=chef.department)
    first = _next(get("Item"))
    for place, (section, text) in enumerate(items):
        item = get("Item").create(kind=key, section=section, name=text, order=first + place)
        for location in PLACES:
            get("ItemScope").create(item=item, location_type=location, max_score=1)


def start(apps, schema_editor):
    get = lambda name: apps.get_model("quality", name).objects
    chef = get("Role").filter(name=JOB).first()
    if chef is None:
        return
    for key, name, period, items in REPORTS:
        if get("ReportType").filter(key=key).exists() or get("ReportType").filter(name=name).exists():
            continue
        _add_report(get, chef, key, name, period, items)
        see = f"report.{key}.view"
        _allow(chef, see, f"report.{key}.edit")
        if chef.parent_id:
            _allow(get("Role").get(pk=chef.parent_id), see)
        # the top management («الإدارة (عرض فقط)») sees it, as it sees the other departments' reports
        _allow(get("Role").filter(code="viewer").first(), see)


class Migration(migrations.Migration):
    dependencies = [("quality", "0161_claim_more_items")]
    operations = [migrations.RunPython(start, migrations.RunPython.noop)]
