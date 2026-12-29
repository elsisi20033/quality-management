"""The permissions: the parts of the system and what can be ticked for each (the jobs' table), the built-in jobs'
starting permissions, and copying a report's permissions to a new report."""
from django.db import transaction

ROLES = [
    ("admin", "مدير النظام"),
    ("quality_manager", "مدير الجودة"),
    ("inspector", "مشرف جودة"),
    ("branch_manager", "مدير فرع"),
    ("viewer", "الإدارة (عرض فقط)"),
]


ROLE_LABELS = dict(ROLES)


ACTIONS = [("view", "يشوف"), ("edit", "يعدّل"), ("delete", "يمسح"), ("approve", "يعتمد"), ("capa", "إجراء تصحيحي"),
           ("dispute", "يعترض على التقييم"), ("counter", "يرفض الاعتراض")]


ACTION_LABELS = dict(ACTIONS)


# «يرفض الاعتراض»: rejects the branch manager's objection to a rating (the item was rated right), e.g. operations
REPORT_ACTIONS = ("view", "edit", "delete", "approve", "capa", "dispute", "counter")


# the parts of the system, in the order shown, with the boxes each one has
AREAS = [
    ("supplier", "🚚 تقييم الموردين (الاستلام)", "يشوف التقارير / يعمل ويعدّل / يمسح", ("view", "edit", "delete")),
    ("complaint", "💬 شكاوى العملاء",
     "يشوف الشكاوى / يسجل ويعدّل / يمسح / يتبلّغ لما الفرع يكتب الإجراء التصحيحي / يكتب إجراء الفرع التصحيحي",
     ("view", "edit", "delete", "approve", "capa")),
    ("complaint_feedback", "📞 الفيد باك والمتابعة",
     "بيكلم العميل بعد ما الشكوى تتراجع ويسجل نتيجة المكالمة (قسم الفيدباك والمتابعة)", ("edit",)),
    ("complaint_charge", "💸 تحميل تعويض الشكاوى",
     "يحدد الشكوى اتأكدت ولا لأ، ويغيّر التعويض يتحمّل على مين (الإدارة، الفرع، إرضاء العملاء) بعد الإرسال", ("edit",)),
    ("complaint_cause", "🎯 مسؤولية الشكوى والسبب الجذري",
     "يحدد المسؤولية على إدارة (إنتاج، مخازن، مشتريات...) فيوصلها تنبيه ويتطلب منها إجراء تصحيحي، ويسجل السبب الجذري",
     ("edit",)),
    ("complaint_talk", "🗨 متابعات الشكوى (الكول سنتر)",
     "يكتب متابعة باسم الكول سنتر على الشكوى، حتى بعد ما الإدارة ترد أو الشكوى تخلص، وبتوصل للإدارات والفرع",
     ("edit",)),
    ("complaint_who", "👤 مين سجّل ومين عدّل الشكوى",
     "يشوف أسماء اللي سجّلوا الشكوى وعدّلوها وعملوا الفيد باك وغيّروا التحميل (بدونها الأسماء دي مخفية)", ("view",)),
    ("complaint_phone", "📱 رقم العميل في الشكاوى",
     "يشوف رقم تليفون العميل (من غيرها بيظهر نجوم ***** في كل حتة: الصفحات والإكسل ورسالة الواتساب والـAPI)",
     ("view",)),
    ("complaint_safety", "🧪 شكاوى سلامة الغذاء",
     "بتوصله كل شكاوى سلامة الغذاء (بول مشرفين الجودة): ياخدها ويحدد الإجراء والمشكلة قائمة ولا لأ", ("edit",)),
    ("pending", "التقارير قبل الاعتماد", "يشوف التقارير اللي لسه مستنية الاعتماد أو اترفضت", ("view",)),
    ("visit_date", "تاريخ الزيارة والزيارة الليلية", "ينقل الزيارة ليوم تاني ويعلّمها زيارة ليلية", ("edit",)),
    ("audit", "سجل التعديلات", "مين غيّر إيه في كل تقرير", ("view",)),
    ("syslog", "📜 سجل النظام", "مين غيّر إيه في المستخدمين والصلاحيات والبنود والإعدادات، ومين مسح إيه", ("view",)),
    ("geo", "مكان حفظ التقرير", "اتحفظ في الفرع ولا على بعد قد إيه، ويتبلغ لو اتحفظ بعيد", ("view",)),
    ("trash", "المحذوفات", "يشوفها ويتبلغ بيها / يرجّعها / يمسحها نهائي", ("view", "edit", "delete")),
    ("approvals", "صفحة الاعتماد", "اللي مستني الاعتماد والإجراء التصحيحي وأرقام الشهر", ("view",)),
    ("approval_settings", "إعدادات الاعتماد", "المدد والخطوات ومين يتبلغ", ("view", "edit")),
    ("dept_items", "📥 بنود الإدارات",
     "يشوف بنود الإجراء التصحيحي اللي اتبعتت لإدارته بسبب نوع السبب / يرد عليها ويقفلها", ("view", "edit")),
    ("claim", "🛠 البلاغات (صيانة وتشغيل وعمالة)",
     "يشوف بلاغات فروعه وإدارته / يفتح بلاغ ويأكد الحل / يمسح / يعتمد البلاغات في فروعه ويوجّهها (ممكن أكتر من حد)", ("view", "edit", "delete", "approve")),
    ("claim_work", "🔧 الرد على البلاغات", "بتوصله بلاغات إدارته (الصيانة، الموارد البشرية، المخازن …): يحط الميعاد ويغيّر الحالة", ("edit",)),
    ("claim_charge", "⚖️ تحديد البند والتحميل في البلاغات",
     "تيم الجودة: بيتبلّغ بكل بلاغ راح للصيانة أو لإدارة في فروعه، ويحدد البند المتأثر ويتحمّل على مين", ("edit",)),
    ("stockout", "⛔ لاست المنتجات (الخلصانة في الفروع)",
     "يشوف المنتجات الخلصانة ووقفت قد إيه / يبلّغ إن منتج خلص وإنه اتوفر / يمسح تبليغ", ("view", "edit", "delete")),
    ("stockout_bar", "📢 شريط لاست المنتجات (الكول سنتر)",
     "الشريط بيظهرله فوق كل صفحة أول ما منتج يخلص، ويوصله تنبيه", ("view",)),
    ("stockout_settings", "إعدادات لاست المنتجات", "قايمة المنتجات، والشريط، والتنبيهات", ("edit",)),
    ("stoppage", "⏸ توقف الفروع عن العمل",
     "يشوف توقف فروعه ومدته وسببه / يسجّل ويعدّل ويقفل التوقف / يمسح", ("view", "edit", "delete")),
    ("stoppage_centre", "🎧 توقف الكول سنتر",
     "يشوف توقف الكول سنتر ومدته وسببه / يسجّل ويعدّل ويقفل التوقف / يمسح", ("view", "edit", "delete")),
    ("stoppage_bar", "📢 شريط توقف العمل",
     "الشريط بيظهرله فوق كل صفحة أول ما مكان مسموحله يشوفه يقف", ("view",)),
    ("stoppage_settings", "إعدادات توقف العمل", "أسباب التوقف، والتنبيهات", ("edit",)),
    ("bread_order", "🍞 أوردرات العيش (الفرع)",
     "يشوف أوردرات العيش لفروعه / يأكد الكميات ويعدّلها ويطلب قبل الديدلاين", ("view", "edit")),
    ("bread_make", "👨‍🍳 الفرن: المطلوب إنتاجه",
     "يشوف كمية كل الفروع في كل أوردر، ويوصله تنبيه بالمطلوب إنتاجه أول ما الديدلاين يوصل", ("view",)),
    ("bread_store", "📦 المخزن: المطلوب من العيش",
     "يشوف كمية كل الفروع في الأوردرات اللي بتروح للمخزن (زي الفينيسيا)، ويوصله تنبيه بيها أول ما الديدلاين يوصل", ("view",)),
    ("bread_schedule", "📅 جدول توريد العيش", "يعدّل كميات الجدول الثابت لفروعه (والإنتاج لكل الفروع)", ("edit",)),
    ("bakery_settings", "إعدادات أوردرات العيش", "المواعيد والديدلاين وتفاصيل الأوردرات، والمجموعات وأنواع العيش", ("edit",)),
    ("maint", "🏗 توجيه وتقرير الصيانة",
     "يشوف مشاكل الصيانة المفتوحة وتقريرها / يحدد كل مشكلة صيانة إنشائية ولا داخل الفرع", ("view", "edit")),
    ("claim_settings", "إعدادات البلاغات", "إدارة الصيانة والموارد البشرية، إدارات التشغيل، خطوات الاعتماد، درجات الاستعجال، ونقل الدرجة", ("edit",)),
    ("legal", "⚖️ الشئون القانونية (المحاضر)", "يشوف محاضر فروعه / يسجّل محضر ويعدّله / يمسح", ("view", "edit", "delete")),
    ("legal_data", "إعدادات الشئون القانونية", "العقوبات ووحداتها، والأحكام اللي من غير عقوبة", ("edit",)),
    ("branches", "الفروع", "", ("view", "edit", "delete")),
    ("items", "البنود والدرجات والمقاييس", "", ("view", "edit", "delete")),
    ("rtypes", "أنواع التقارير ومواعيدها", "", ("view", "edit", "delete")),
    ("supplier_data", "المنتجات والموردين وأسباب الرفض", "", ("view", "edit", "delete")),
    ("complaint_data", "إعدادات الشكاوى", "أنواع المشاكل والأسباب والمسؤولين والإدارات وباقي القوايم",
     ("view", "edit", "delete")),
    ("users", "المستخدمين", "", ("view", "edit", "delete")),
    ("jobs", "الوظائف والهيكل التنظيمي", "", ("view", "edit", "delete")),
    ("substitutes", "🔁 بديل الإجازات",
     "مين بياخد خطوات الاعتماد بتاعة مين وقت الغياب: للي تحته في الهيكل (أو للكل لو معاه «المستخدمين — يعدّل»)",
     ("view", "edit")),
    ("plan", "خطة الزيارات", "يشوف خطته وخطة فريقه / يخطط لفريقه / يشيل من الخطة", ("view", "edit", "delete")),
    ("analysis", "التحليل", "", ("view",)),
    ("builder", "📐 صانع التقارير", "يعمل تقارير بنفسه من أي بيانات مسموحله يشوفها / يحفظها ويشاركها مع وظايف",
     ("view", "edit")),
    ("targets", "🎯 أهداف الفروع والأقسام", "النسبة المطلوبة لكل فرع ولكل قسم (بتظهر في اللوحة والتقرير الأسبوعي)",
     ("view", "edit")),
    ("export", "تصدير PDF و Excel", "", ("view",)),
    ("due_watch", "الفروع اللي لسه معملتش", "في اللوحة، ونسخة من تنبيهات التأخير للي تحته", ("view",)),
    ("digest", "التقرير الأسبوعي", "يفتح التقارير / يغيّر إعداداته ويعمله يدوي", ("view", "edit")),
    ("early", "📉 الإنذار المبكر", "يشوف الفروع اللي تقييمها نزل أو شكاويها زادت ويتبلغ بيها / يغيّر إعداداته",
     ("view", "edit")),
    ("team", "فريقي", "اللي تحته في الهيكل وبيعملوا إيه", ("view",)),
    ("departments", "🏢 لوحات الإدارات", "تقارير كل إدارة قدام أهدافها، والشكاوى اللي بتروحلها، وعدد ناسها", ("view",)),
    ("team_map", "خريطة الفريق", "أماكن المشرفين وهما في الشيفت", ("view",)),
    ("api", "مفاتيح الـAPI", "يشوف التوثيق والمفاتيح / يعمل مفتاح / يلغي مفتاح أو ربط", ("view", "edit", "delete")),
    ("server", "🖥 موارد الجهاز", "المعالج والذاكرة والمساحة وحالة الخدمات والنسخ الاحتياطية، وتنبيه في اللوحة",
     ("view",)),
    ("guide_settings", "إعدادات فيديوهات الشرح", "يضيف الفيديوهات ويحدد كل فيديو لمين، ويشوف مين اتفرج ويفكّر الباقي", ("edit",)),
    ("general", "⚙ الإعدادات العامة",
     "الدرجات، أيام الإجازة، الزيارة الليلية، الصور، الموقع، خطة الزيارات، التحليل وحدود موارد الجهاز",
     ("view", "edit")),
]


AREA_LABELS = {code: label for code, label, _, _ in AREAS}


# the sections of the permission table, the same parts as «الإعدادات»: (key, icon, title, the parts in it);
# the report rows come first, and a part missing here goes to the last section
CAP_GROUPS = [
    ("reports", "📋", "التقارير", ()),
    ("quality", "🛡", "الجودة والتقييمات والاعتماد",
     ("pending", "approvals", "visit_date", "audit", "geo", "approval_settings", "dept_items",
      "claim", "claim_work", "claim_charge", "maint", "claim_settings", "stockout", "stockout_bar", "stockout_settings",
       "stoppage", "stoppage_centre", "stoppage_bar", "stoppage_settings", "bread_order", "bread_make", "bread_store",
       "bread_schedule", "bakery_settings", "branches", "items", "rtypes",
      "targets", "plan", "due_watch", "early", "digest", "analysis", "builder", "export")),
    ("suppliers", "🚚", "الموردين والاستلام", ("supplier", "supplier_data")),
    ("complaints", "💬", "الشكاوى",
     ("complaint", "complaint_feedback", "complaint_charge", "complaint_cause", "complaint_talk", "complaint_who", "complaint_phone", "complaint_safety",
      "complaint_data")),
    ("legal", "⚖️", "الشئون القانونية", ("legal", "legal_data")),
    ("people", "👥", "المستخدمين والفريق", ("users", "jobs", "substitutes", "team", "departments", "team_map", "guide_settings")),
    ("system", "🔒", "الحماية والنظام", ("syslog", "trash", "api", "server", "general")),
]


def cap_group(code):
    """The section of the permission table a row (report.<key> or a part of the system) is in."""
    if code.startswith("report."):
        return "reports"
    return next((key for key, _, _, codes in CAP_GROUPS if code in codes), CAP_GROUPS[-1][0])


# outside the matrix
EXTRAS = [
    ("view_all", "يشوف كل الفروع", "من غير ما تحدد له فروع"),
    ("shift", "شريط الشيفت (تتبع الموقع)", "يبدأ وينهي الشيفت، ومكانه بيظهر لمديره على خريطة الفريق طول الشيفت"),
]


# landing page after login: (url name, label)
LANDINGS = [
    ("dashboard", "لوحة التحكم"),
    ("list", "التقارير"),
    ("entry", "تقرير جديد"),
    ("approvals", "الاعتماد"),
    ("plan", "خطة الزيارات"),
    ("analysis", "التحليل"),
    ("team", "فريقي"),
    ("suppliers", "تقييم الموردين"),
    ("complaints", "شكاوى العملاء"),
    ("legal", "الشئون القانونية"),
]


LANDING_LABELS = dict(LANDINGS)


DEFAULT_LANDING = {"quality_manager": "list", "inspector": "entry"}


def _report_keys():
    from ..models import report_types
    return list(report_types())


def report_cap(key, action):
    return f"report.{key}.{action}"


def matrix_rows():
    """[(code, label, help, actions)]: one row per report type, then the other parts of the system."""
    from ..models import report_types
    rows = [(f"report.{k}", f"{t.icon} {t.name}".strip(), "" if t.active else "متوقف", REPORT_ACTIONS)
            for k, t in report_types().items()]
    return rows + AREAS


def all_caps():
    return [c for c, _, _ in EXTRAS] + [f"{code}.{a}" for code, _, _, acts in matrix_rows() for a in acts]


def admin_caps():
    """A system admin has every permission except being tracked on shift."""
    return [c for c in all_caps() if c != "shift"]


# permissions anyone who manages users may tick for others, even without having them
FREE_CAPS = {"shift", "report.visit.edit"}


def cap_matrix(ticked, mine):
    """Context for the permission table on the job and user pages: `groups`, one per section of CAP_GROUPS, each with
    its columns (`actions`) and rows with a cell per column (None where the part has no such box), and `extras`
    (outside the table). `locked` = the editor lacks it."""
    cell = lambda c: {"code": c, "on": c in ticked, "locked": c not in mine and c not in FREE_CAPS}
    rows = matrix_rows()
    groups = []
    for key, icon, title, _ in CAP_GROUPS:
        mine_rows = [r for r in rows if cap_group(r[0]) == key]
        # only the columns this section has boxes in
        acts = [(a, label) for a, label in ACTIONS if any(a in r[3] for r in mine_rows)]
        if mine_rows:
            groups.append({"key": key, "icon": icon, "title": title, "actions": acts,
                           "rows": [{"code": code, "label": label, "help": help_,
                                     "cells": [{**cell(f"{code}.{a}"), "action": name} if a in r_acts else None
                                               for a, name in acts]}
                                    for code, label, help_, r_acts in mine_rows]})
    return {"groups": groups,
            "extras": [{"label": label, "help": help_, **cell(c)} for c, label, help_ in EXTRAS]}


def caps_summary(caps):
    """Short lines for the org chart: «الفروع: يشوف، يعدّل» per part that has any box ticked."""
    out = [label for c, label, _ in EXTRAS if c in caps]
    for code, label, _, acts in matrix_rows():
        on = [ACTION_LABELS[a] for a in acts if f"{code}.{a}" in caps]
        if on:
            out.append(f"{label}: {'، '.join(on)}")
    return out


def _defaults():
    """The built-in jobs' starting permissions (same access as before the matrix)."""
    full = lambda *areas: {f"{a}.{x}" for a in areas for x in ("view", "edit", "delete")}
    everyone = {"approvals.view", "analysis.view", "export.view", "early.view"}
    rep = lambda key, acts: {report_cap(key, {"v": "view", "e": "edit", "d": "delete", "a": "approve",
                                              "c": "capa", "x": "dispute"}[x]) for x in acts}
    return {
        "quality_manager": {"view_all", *everyone, "builder.view", "builder.edit", *rep("quality", "veda"), *rep("maintenance", "veda"),
                            *rep("visit", "vda"), "pending.view", "visit_date.edit", "audit.view", "geo.view",
                            "approval_settings.view", "approval_settings.edit", "dept_items.view", "dept_items.edit",
                            *full("branches", "items", "rtypes"),
                            "targets.view", "targets.edit",
                            "plan.view", "plan.edit", "plan.delete", "due_watch.view", "digest.view", "digest.edit",
                            "early.edit", "claim.view", "claim_charge.edit", "claim_settings.edit",
                            "team.view", "team_map.view", *full("supplier", "supplier_data"),
                            "complaint.view", "complaint.approve", *full("complaint_data")},
        "inspector": {"shift", *everyone, *rep("quality", "ve"), *rep("maintenance", "ve"), "pending.view", "claim.view", "claim_charge.edit",
                      "plan.view", "due_watch.view", "supplier.view", "supplier.edit",
                      "complaint_safety.edit"},
        "branch_manager": {*everyone, *rep("quality", "vcx"), *rep("maintenance", "vcx"), *rep("visit", "ve"),
                           "plan.view", "complaint.view", "complaint.capa", "complaint_phone.view",
                           "claim.view", "claim.edit", "bread_order.view", "bread_order.edit", "bread_schedule.edit"},
        "viewer": {"view_all", *everyone, "builder.view", "builder.edit", *rep("quality", "v"), *rep("maintenance", "v"), *rep("visit", "v"),
                   "digest.view", "complaint.view", "claim.view"},
    }


@transaction.atomic
def _rewrite_caps(change):
    """Apply `change(list) -> list` to every job's and every hand-picked user's permissions."""
    from ..models import Profile, Role
    for r in Role.objects.select_for_update():   # locked: a permission taken away just now isn't written back
        new = change(list(r.caps))
        if new != list(r.caps):
            r.caps = new
            r.save(update_fields=["caps"])
    for p in Profile.objects.select_for_update().exclude(caps=None):
        new = change(list(p.caps))
        if new != list(p.caps):
            p.caps = new
            p.save(update_fields=["caps"])
    forget_roles()


def copy_report_caps(src, dst):
    """A new report type `dst` starts with the boxes of report `src`, on every job and hand-picked user."""
    def change(caps):
        have = set(caps)
        return caps + [report_cap(dst, a) for a in REPORT_ACTIONS
                       if report_cap(src, a) in have and report_cap(dst, a) not in have]
    _forget_types()
    _rewrite_caps(change)


def drop_report_caps(key):
    prefix = f"report.{key}."
    _rewrite_caps(lambda caps: [c for c in caps if not c.startswith(prefix)])


def _forget_types():
    from .. import models
    models._types["rows"] = None


# imported last: these parts use each other, so each loads completely before the other one
from .roles import forget_roles  # noqa: E402
