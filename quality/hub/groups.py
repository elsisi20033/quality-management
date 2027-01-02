"""The groups of «الإعدادات» and the pages in each one. A page shows only to people with its permission, and a group
with no page for them is left out."""
from django.urls import reverse


def _page(title, help_text, name, on, query="", words=""):
    """One settings page. `name`: its URL's name; `query`: what follows the address («?tab=…» or «#…»); `on`: whether
    this person may open it; `words`: other words people may search for."""
    return {"title": title, "help": help_text, "name": name, "url": reverse(name) + query, "on": bool(on),
            "words": words}


def _approval_state():
    """«شغال في 2 من 9 تقارير»: how many report types go through approval."""
    from ..models import ApprovalPolicy, report_types
    kinds = list(report_types())
    on = ApprovalPolicy.objects.filter(kind__in=kinds, enabled=True).count()
    return f"شغال في \u2068{on}\u2069 من \u2068{len(kinds)}\u2069 تقارير"


def _all_groups(p, sees_alerts):
    """Every group: (key, icon, title, help, pages). `p`: the person's permissions (perm_map)."""
    complaint, supplier = p["complaint_data"]["view"], p["supplier_data"]["view"]
    approval, general, digest = p["approval_settings"]["view"], p["general"]["view"], p["digest"]["edit"]
    return [
        ("reports", "🏬", "الفروع والتقارير", "الفروع، البنود، أنواع التقارير، الأهداف", [
            _page("الفروع والبنود", "الفروع ومكانها، والبنود ودرجاتها وطرق التقييم", "setup", p["setup"],
                  words="فرع بند قسم درجة طريقة تقييم لصق إكسيل"),
            _page("أنواع التقارير ومواعيدها", "التقارير اللي بتتعمل، وآخر معاد لكل تقرير", "setup",
                  p["rtypes"]["view"], "#rtype", "تقرير جديد تشيك ليست معاد"),
            _page("أهداف الفروع والأقسام", "النسبة المطلوبة لكل فرع ولكل قسم", "targets", p["targets"]["view"]),
            _page("حدود الألوان والتقييم", "أخضر وأصفر وأحمر من كام: الدرجات، الإجراءات في وقتها، رفض الموردين",
                  "general_settings", general, "?s=grades,ontime,suppliers", "نسبة لون ممتاز مقبول ضعيف حد هدف مورد"),
        ]),
        ("approval", "✅", "الاعتماد والإجراء التصحيحي", "الخطوات، المدد، التصعيد، البديل", [
            _page("خطوات الاعتماد", _approval_state() if approval else "", "approval_settings", approval,
                  words="إعدادات الاعتماد مدة مراحل"),
            _page("أنواع الأسباب", "أسباب المشاكل، والإدارة اللي يتبعتلها كل سبب", "cause_types", approval),
            _page("البلاغات", "الفرع يبلّغ عن المشكلة قبل الزيارة: الصيانة والتشغيل، الاستعجال، ونقل الدرجة",
                  "claim_settings", p["claim_settings"]["edit"], words="بلاغ صيانة تشغيل عمالة موارد بشرية عطل استعجال"),
            _page("لاست المنتجات", "قايمة المنتجات الخلصانة، والشريط اللي بيظهر عند الكول سنتر", "stockout_settings",
                  p["stockout_settings"]["edit"], words="منيو خلص نفد كول سنتر متوفر"),
            _page("توقف العمل", "أسباب توقف الفروع والكول سنتر، وتنبيهات التوقف", "stoppage_settings",
                  p["stoppage_settings"]["edit"], words="واقف عطل قفل كول سنتر سبب مدة"),
            _page("أوردرات العيش", "مواعيد الأوردرات والديدلاين، المجموعات وأنواع العيش، وإيه اللي بيروح للمخزن", "bakery_settings",
                  p["bakery_settings"]["edit"], words="فرن مخزن فينيسيا خبز شامي حبة كاملة رغيف توريد جدول ديدلاين"),
            _page("بديل الإجازات", "مين ياخد خطوات مين وقت الغياب", "substitutes", p["substitutes"]["view"],
                  words="غياب أجازة نيابة"),
        ]),
        ("complaints", "💬", "الشكاوى", "المشاكل والأسباب، وقوايم شاشة الشكوى", [
            _page("المشاكل والأسباب", "نوع المشكلة وأسبابها والمسؤولين عنها", "complaint_settings", complaint,
                  "?tab=types"),
            _page("المسؤولين والإدارات", "كل مسؤول تبع أنهي إدارة، ومين يوصله إشعار الشكوى", "complaint_settings",
                  complaint, "?tab=resp"),
            _page("قوايم شاشة الشكوى", "طرق الطلب، الإجراءات، ردود العميل، التعويض، المتابعة", "complaint_settings",
                  complaint, "?tab=channels", "Hotline طلبات واتساب رصيد محفظة استرجاع نقدي منتج بديل"),
            _page("تحليل الوقت", "تقسيم اليوم في لوحة الشكاوى", "complaint_settings", complaint, "?tab=time"),
            _page("الشكاوى في الزيارات", "الشكاوى اللي بتظهر للمشرف، واقتراحات الخطة", "general_settings", general,
                  "?s=followup"),
        ]),
        ("suppliers", "🚚", "الموردين والاستلام", "المنتجات، الموردين، أسباب الرفض", [
            _page("المنتجات والموردين", "القايمتين اللي بيتختار منهم وقت الاستلام", "supplier_data", supplier,
                  "?tab=products"),
            _page("أسباب الرفض وملاحظات القبول", "اللي بيتعلّم عليه وقت الاستلام", "supplier_data", supplier,
                  "?tab=reasons", "سلامة الغذاء"),
        ]),
        ("legal", "⚖️", "الشئون القانونية", "العقوبات والأحكام في المحاضر", [
            _page("الشئون القانونية", "العقوبات ووحداتها، والأحكام اللي من غير عقوبة", "legal_settings", p["legal_data"]["edit"],
                  words="محضر محاضر الشؤون قضية غرامة غلق مصادرة حبس براءة إيقاف العقوبة"),
            _page("الشهادات الصحية وربط الـHR", "أسامي الموظفين من سيستم الـHR، وترتيب الوظايف", "hr_settings",
                  p["general"]["edit"], words="موظف موظفين شهادة صحية منقطع موارد بشرية مفتاح ربط"),
        ]),
        ("people", "👥", "الناس والصلاحيات", "المستخدمين، الوظايف، الإدارات", [
            _page("المستخدمين", "الحسابات وفروع كل واحد وصلاحياته", "users", p["users"]["view"],
                  words="حساب كلمة سر كود الموظف"),
            _page("الوظايف والإدارات", "الهيكل، وصلاحيات كل وظيفة، والإدارات", "org", p["jobs"]["view"],
                  words="صلاحيات وظيفة إدارة"),
            _page("الحسابات الغايبة", "اللي بطّل يفتح البرنامج: بعد كام يوم، ومين يتبلغ", "absent_settings",
                  p["users"]["edit"], words="غايب مابيفتحش آخر ظهور شغل واقف"),
            _page("فيديوهات الشرح", "الفيديوهات اللي بتشرح البرنامج، كل فيديو لمين، ومين اتفرج", "guide_settings",
                  p["guide_settings"]["edit"], words="فيديو تدريب تعليم شرح اتفرج تذكير"),
        ]),
        ("alerts", "🔔", "التنبيهات والتقارير الدورية", "مين يوصله إيه وإمتى", [
            _page("التنبيهات", "كل تنبيه: شغال ولا لأ، مين يوصله ونصه", "alert_settings", sees_alerts,
                  words="إشعار رسالة مين يتبلغ نسخة"),
            _page("الإنذار المبكر", "إمتى الفرع يتعمله إنذار: تقييمه نزل أو شكاويه زادت", "early_settings",
                  p["early"]["edit"], words="تحذير نزول زيادة شكاوى"),
            _page("التقرير الأسبوعي", "مين يوصله وإمتى", "digests", digest),
            _page("التقرير الشهري للفروع", "PDF لكل فرع كل شهر: مين يوصله وإمتى", "monthly", digest,
                  words="ملخص كلود"),
        ]),
        ("system", "⚙️", "شكل البرنامج والنظام", "الاسم، أيام الإجازة، اللوحة، الحماية", [
            _page("اسم البرنامج واللوجو", "الاسم واللون واللوجو، وحركة الواجهة", "general_settings", general,
                  "?s=brand,motion", "أنيميشن حركة تأثيرات"),
            _page("تسهيل الاستخدام", "البحث، «تراجع» بعد المسح، الاعتماد من القايمة", "general_settings", general,
                  "?s=easier", "بحث تراجع اعتماد هدف البند اللي بعده اتغير مقارنة الزيارة اللي فاتت رسم صورة سهم دايرة يتحدث لوحده الجديد المرة اللي فاتت ملاحظات جاهزة إجراء تصحيحي إجابات جاهزة"),
            _page("تصحيح الكتابة", "تصحيح الأخطاء الإملائية قبل الحفظ: فين، وأنهي خدمة", "spelling_settings",
                  p["general"]["edit"], words="إملاء املائية ذكاء اصطناعي Gemini Groq جيمناي مفتاح"),
            _page("أيام الإجازة والزيارة الليلية", "الأيام اللي مش بتتحسب في المدد، وساعات الليل",
                  "general_settings", general, "?s=week"),
            _page("لوحة المتابعة والتحليل", "الفترة وترتيب الأجزاء وأيام الخطة", "general_settings", general,
                  "?s=analysis,dashboard"),
            _page("ترتيب القايمة الرئيسية", "أنهي أيقونة الأول، وعددهم على الموبايل", "general_settings", general,
                  "?s=menu", "أيقونات الواجهة المنيو الشريط المزيد"),
            _page("الصور والفيديو", "العدد والحجم في التقارير والشكاوى", "general_settings", general, "?s=photos"),
            _page("الفتح من غير نت", "الزيارات والإجراءات اللي بتتحفظ على الموبايل", "general_settings", general,
                  "?s=offline", "أوفلاين النت فاصل زيارات محفوظة"),
            _page("رسالة وقت التحديث", "اللي بيظهر للناس والبرنامج بيتحدّث", "general_settings", general,
                  "?s=updating", "جاري التحديث نسخة جديدة واقف"),
            _page("اختيارات فنية", "مكان الموبايل، ملفات PDF والإكسيل، صانع التقارير، حدود الجهاز",
                  "general_settings", general, "?s=geo,exports,builder,errors,server"),
            _page("الحماية", "الدخول بالبصمة، والأجهزة والشبكات والدول المسموحة", "security", p["syslog"]["view"],
                  words="دولة شبكة حظر بصمة وش"),
            _page("مفاتيح الـAPI و MCP", "الربط مع برامج تانية ومع كلود", "api_docs", p["api"]["view"]),
            # allowed to connect Claude but not to see the API keys: the same page, MCP part only
            _page("ربط Claude (MCP) والـAPI", "لينك الـMCP ومفاتيح API بصلاحياتك", "api_docs",
                  p["mcp"] and not p["api"]["view"], "#mcp"),
        ]),
    ]


def visible_groups(user):
    """The groups this person sees, each with only the pages they may open."""
    from .. import alerts
    from ..permissions import perm_map
    sees_alerts = any(alerts.may(user, part["view"]) for part in alerts.parts())
    out = []
    for key, icon, title, help_text, pages in _all_groups(perm_map(user), sees_alerts):
        pages = [page for page in pages if page["on"]]
        if pages:
            out.append({"key": key, "icon": icon, "title": title, "help": help_text, "pages": pages})
    return out


def visible_tools(user):
    """«السجلات والمتابعة»: pages to look things up in, not settings. Kept apart so they don't crowd the groups."""
    from ..permissions import perm_map
    p = perm_map(user)
    pages = [
        _page("المحذوفات", "كل حاجة اتمسحت: ترجّعها أو تمسحها نهائي", "trash", p["trash"]["view"]),
        _page("سجل النظام", "مين غيّر إيه وإمتى", "syslog", p["syslog"]["view"]),
        _page("سجل الدخول", "مين دخل ومن فين", "security", p["syslog"]["view"], "#log"),
        _page("موارد الجهاز", "المعالج والذاكرة والمساحة وحالة الخدمات", "server", p["server"]["view"],
              words="سيرفر نسخة احتياطية"),
        _page("الأخطاء", "اللي عطل في البرنامج نفسه، وكام مرة", "errors", p["server"]["view"], words="عطل خطأ مشكلة 500"),
    ]
    return [page for page in pages if page["on"]]
