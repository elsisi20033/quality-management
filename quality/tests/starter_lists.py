"""Made-up lists the tests work with: complaint types, causes, responsibles and choices, the complaint safety
actions and the supplier reasons. A real install starts with none of them (each company writes its own from the
settings pages), so the tests add these once per test database (helpers.setUpModule)."""

# (type, opens a corrective action, its causes, the responsibles that may be chosen with it); a type named
# «سلامة …» goes to the quality supervisors instead (safety_pool)
TYPES = [
    ("نقص عدد", False, ["خطأ موظف فرع", "خطأ في تسجيل الطلب"], ["الفرع - تعبئة", "الطيار", "الكول سنتر", "إرضاء عميل"]),
    ("أوردر مختلف", False, ["خطأ موظف فرع", "خطأ في تسجيل الطلب"], ["الفرع - تعبئة", "الفرع - تجهيز", "الكول سنتر"]),
    ("جودة", False, ["البرودة", "جودة العيش", "جودة"], ["الفرع - تجهيز", "الفرع - تعبئة", "الطيار", "إرضاء عميل"]),
    ("سلامة غذاء", False, ["جسم غريب", "منتج فاسد"], ["الفرع - تجهيز", "الكول سنتر", "إرضاء عميل"]),
    ("تأخير", False, ["خطأ موظف فرع", "خطأ في تسجيل الطلب"], ["الفرع - تجهيز", "الطيار", "الكول سنتر"]),
]
# (responsible, its department, asks for the driver's name)
RESPONSIBLES = [("الفرع - تجهيز", "التشغيل", False), ("الفرع - تعبئة", "التشغيل", False),
                ("موظف فرع", "التشغيل", False), ("الطيار", "الدليفري", True),
                ("الكول سنتر", "الكول سنتر", False), ("إرضاء عميل", "الكول سنتر", False)]
# the cause's usual responsible (type, cause) -> responsible
DEFAULTS = {("نقص عدد", "خطأ موظف فرع"): "الفرع - تعبئة", ("نقص عدد", "خطأ في تسجيل الطلب"): "الكول سنتر",
            ("أوردر مختلف", "خطأ موظف فرع"): "الفرع - تعبئة", ("أوردر مختلف", "خطأ في تسجيل الطلب"): "الكول سنتر",
            ("جودة", "البرودة"): "الفرع - تجهيز", ("جودة", "جودة العيش"): "الفرع - تجهيز",
            ("جودة", "جودة"): "الفرع - تجهيز", ("سلامة غذاء", "جسم غريب"): "الفرع - تجهيز",
            ("سلامة غذاء", "منتج فاسد"): "الفرع - تجهيز", ("تأخير", "خطأ موظف فرع"): "الفرع - تجهيز",
            ("تأخير", "خطأ في تسجيل الطلب"): "الكول سنتر"}
# kind -> [(name, flag)]; a ticked channel is the form's default
OPTIONS = {
    "channel": [("Hotline", True), ("Take away", False), ("Talabat", False), ("WhatsApp", False), ("Fast", False)],
    "action": [("إرسال النواقص", False), ("استبدال الطلب", False), ("اعتذار وتوضيح فقط", False)],
    "reply": [("تقبل الاعتذار", False), ("تم إرضاؤه بالتعويض", True), ("رفض الاعتذار", False)],
    "comp": [("منتج بديل/مجاني", True), ("استرجاع نقدي", True), ("توصيل مجاني", True)],
    "final": [("تحميل", False), ("ارضاء", False), ("تنبيه", False)],
    "feedback": [("تم حل الشكوى بشكل مرضي", False), ("العميل مش بيرد", False), ("العميل لسه مش راضي", False)],
}
SAFETY_ACTIONS = ["زيارة الفرع", "مراجعة الكاميرات", "سحب عينة"]
# supplier reasons by group
REASONS = {"safety": ["درجة الحرارة مش مظبوطة", "تاريخ صلاحية قريب"],
           "quality": ["شكل المنتج مش سليم", "وزن ناقص"],
           "accept": ["الفاتورة مش موجودة", "بيانات الكيس ناقصة"]}


def seed():
    """Adds the lists to the test database, once."""
    from ..models import (ComplaintCause, ComplaintOption, ComplaintResponsible, ComplaintType, Department,
                          RejectReason)
    if ComplaintType.objects.exists():
        return
    depts = {d.name: d for d in Department.objects.all()}
    resps = {}
    for n, (name, dept, driver) in enumerate(RESPONSIBLES):
        if dept not in depts:   # after a live-server test the database is empty: the migrations' rows are gone
            depts[dept] = Department.objects.create(name=dept, order=len(depts), takes_complaints=True)
        resps[name] = ComplaintResponsible.objects.create(name=name, department=depts[dept], asks_driver=driver,
                                                          asks_agent=name == "الكول سنتر", order=n)
    for n, (name, capa, causes, rs) in enumerate(TYPES):
        t = ComplaintType.objects.create(name=name, opens_capa=capa, order=n, safety_pool=name.startswith("سلامة"),
                                         asks_dept_action=name.startswith("سلامة"))
        t.responsibles.set([resps[r] for r in rs])
        for m, cause in enumerate(causes):
            ComplaintCause.objects.create(type=t, name=cause, order=m,
                                          responsible=resps.get(DEFAULTS.get((name, cause), "")))
    for kind, rows in OPTIONS.items():
        for n, (name, flag) in enumerate(rows):
            ComplaintOption.objects.create(kind=kind, name=name, flag=flag, order=n)
    for n, name in enumerate(SAFETY_ACTIONS):
        ComplaintOption.objects.create(kind="safety", name=name, order=n)
    order = 0
    for group, names in REASONS.items():
        for name in names:
            order += 1
            RejectReason.objects.create(group=group, name=name, order=order)
