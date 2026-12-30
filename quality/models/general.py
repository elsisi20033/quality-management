"""«الإعدادات العامة» (one row): the numbers the whole app works with — grades, the weekend, night visits, photos,
the phone's location, the visit plan, company-wide problems, the server's limits. Read through quality/general.py
(kept in memory for a few seconds) and changed from its page."""
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models


def _weekend():
    return [4, 5]   # Friday, Saturday (datetime.weekday())


def _video_kinds():
    return ["mp4", "mov", "webm", "3gp"]   # what phones record (iPhone = mov, Android = mp4 / 3gp)


def _server_limits():
    """(warning, danger) of each reading of «موارد الجهاز»: at or above them the number turns yellow / red."""
    return {"cpu": [70, 90], "load": [1.0, 2.0], "mem": [85, 95], "swap": [25, 60], "disk": [80, 90],
            "temp": [80, 92], "db_ms": [200, 1000], "backup": [26, 50],
            "restore_test": [40, 70]}


def _builder_sources():
    """«صانع التقارير»: every kind of data is offered at first (builder/sources.py: SOURCES)."""
    return ["evaluations", "lines", "actions", "complaints", "suppliers", "plan"]


def _dash_order():
    """«لوحة المتابعة»: its parts in their starting order (quality/dashboard_layout.py: BLOCKS)."""
    from ..dashboard_layout import default_order
    return default_order()


def _menu_order():
    """The main menu: its links in their starting order (quality/main_menu.py: LINKS)."""
    from ..main_menu import default_order
    return default_order()


def _num(label, default, low, high, help_text=""):
    return models.PositiveIntegerField(label, default=default, help_text=help_text,
                                       validators=[MinValueValidator(low), MaxValueValidator(high)])


class GeneralSettings(models.Model):
    # the app's name, color and logo (quality/brand.py): what the pages and the phone's home screen show
    app_name = models.CharField("اسم البرنامج", max_length=60, default="إدارة الجودة",
                                help_text="بيظهر فوق في كل صفحة، وفي صفحة الدخول، وتحت أيقونة البرنامج على الموبايل.")
    theme_color = models.CharField("لون شريط الموبايل", max_length=7, default="#0d7f63",
                                   validators=[RegexValidator(r"^#[0-9a-fA-F]{6}$", "اكتب اللون كده: # وبعدها 6 حروف أو أرقام.")],
                                   help_text="لون الشريط اللي فوق في الموبايل لما البرنامج يتفتح، زي #0d7f63.")
    logo = models.ImageField("اللوجو", upload_to="brand/", blank=True,
                             help_text="صورة PNG أو JPG. منها بتتعمل أيقونة البرنامج على الموبايل. "
                                       "من غيرها بيظهر شعار البرنامج العادي.")
    # the movement of the pages (motion.css, motion.js, live-filter.js)
    motion = models.BooleanField(
        "حركة الواجهة", default=True,
        help_text="الزراير بترد على اللمس، والصفحات والأرقام بتتحرك، والفلتر بيغيّر النتيجة من غير تحميل الصفحة. "
                  "اللي قافل الحركة من إعدادات جهازه مش هتظهرله.")
    sheets = models.BooleanField(
        "الشبابيك تطلع من تحت على الموبايل", default=True,
        help_text="قايمة الحساب ورفض التقرير وتغيير تاريخه و«لسه فاضل» بيطلعوا من تحت، وبيتقفلوا بالسحب لتحت. "
                  "لو مقفولة: الرفض والتاريخ بيفتحوا في نص الشاشة.")
    instant = models.BooleanField(
        "النتيجة تظهر على طول", default=True,
        help_text="في صفحة التنبيهات: التنبيه بيتعلّم مقروء أو بيتمسح أول ما تدوس، من غير ما يستنى السيرفر. "
                  "لو ماتحفظش بيرجع زي ما كان ومعاه رسالة.")
    skeletons = models.BooleanField(
        "شكل المحتوى وهو بيحمّل", default=True,
        help_text="سطور رمادي مكان نتيجة البحث، ومربع رمادي مكان الصورة، لحد ما يوصلوا.")
    haptics = models.BooleanField(
        "هزة خفيفة مع اللمس", default=True,
        help_text="لما تختار تقييم أو تحفظ أو تعتمد. على موبايلات الأندرويد بس: متصفح الآيفون مابيسمحش بيها.")
    # «تسهيل الاستخدام»: the short cuts of the daily work, each with its own switch
    easy_next = models.BooleanField(
        "النزول للبند اللي بعده في التقييم", default=True,
        help_text="بعد ما تقيّم بند الصفحة بتنزل للي بعده لوحدها. البند اللي فيه مشكلة بيستنى لحد ما تكتب الملاحظة.")
    easy_approve = models.BooleanField(
        "الاعتماد من القايمة", default=True,
        help_text="زرار «قبول» جنب كل تقرير مستني اعتمادك، أو اسحبه لليمين. الرفض بيفضل جوّه التقرير علشان السبب.")
    easy_undo = models.BooleanField(
        "«تراجع» بعد المسح", default=True,
        help_text="المسح بيتم من أول ضغطة ومعاه زرار «تراجع». لو مقفولة: البرنامج بيسأل «متأكد؟» قبل المسح.")
    undo_seconds = _num("«تراجع» بيفضل ظاهر (ثانية)", 7, 3, 60)
    easy_search = models.BooleanField(
        "البحث من أي صفحة", default=True,
        help_text="علامة البحث فوق في كل صفحة: بتلاقي الفرع والتقرير والشكوى والصفحة، وكل واحد بيشوف اللي مسموح له بس.")
    search_rows = _num("أقصى نتايج لكل نوع في البحث", 5, 1, 30)
    easy_changes = models.BooleanField(
        "«إيه اللي اتغيّر» في أول التقرير", default=True,
        help_text="المشاكل اللي اتحلّت، واللي لسه موجودة، والجديدة، بالمقارنة بالزيارة اللي قبلها لنفس الفرع.")
    easy_last_time = models.BooleanField(
        "التقرير فاكر الفرع", default=True,
        help_text="قدام كل بند في التقرير الجديد: تقييمه وملاحظته وصورته في الزيارة اللي فاتت، وملاحظات جاهزة بتتكتب بدوسة. "
                  "التقييم نفسه مابيتملاش لوحده.")
    note_tips = _num("ملاحظات جاهزة لكل بند", 3, 0, 8,
                     "اللي اتكتبت قبل كده على نفس البند، الأكتر استعمال الأول. 0 معناه من غير ملاحظات جاهزة.")
    note_tips_days = _num("الملاحظات الجاهزة من آخر كام يوم", 180, 30, 730)
    easy_answers = models.BooleanField(
        "الإجراء التصحيحي بصورة ودوسة", default=True,
        help_text="في صفحة الإجراء: صورة بعد التصحيح الأول، وبعدها إجابة كاملة اتقبلت قبل كده على نفس البند بدوسة واحدة، "
                  "وتقدر تعدّل فيها. لو اتقفل: كل خانة بتتكتب لوحدها.")
    easy_draw = models.BooleanField(
        "الرسم على الصورة", default=True,
        help_text="قلم على كل صورة جديدة قبل ما تتبعت: دايرة أو سهم على مكان المشكلة، في التقرير والبلاغ والشكوى والاستلام.")
    easy_live = models.BooleanField(
        "البرنامج يتحدّث لوحده", default=True,
        help_text="رقم الجرس و«مطلوب منك» وقايمة الاعتماد بيتغيّروا والصفحة مفتوحة. الجديد بيستنى ورا زرار «وصل 2 جداد، اعرضهم».")
    live_seconds = _num("بيسأل على الجديد كل كام ثانية", 60, 20, 120)
    pages_ahead = _num("صفحات تجهز قبل ما تدوس عليها", 2, 0, 5,
                       "أول كام تقرير في «مطلوب منك» وفي قايمة التقييمات: بيفتحوا على طول. 0 معناه من غير تجهيز.")
    easy_goal = models.BooleanField(
        "علامة تحقيق الهدف", default=True,
        help_text="بتظهر مرة واحدة بعد حفظ تقرير وصّل الفرع لهدفه. لو الهدف ماتحققش مفيش حاجة بتظهر.")
    # grades of a report's percentage (dashboard, reports, PDF, Excel, API)
    grade_good = _num("«ممتاز» من", 90, 1, 100, "النسبة دي أو أكتر = ممتاز (أخضر).")
    grade_mid = _num("«مقبول» من", 75, 0, 100, "من النسبة دي لحد «ممتاز» = مقبول (أصفر)، وأقل منها = ضعيف (أحمر).")
    target_near = _num("«قريب من الهدف» لحد", 5, 0, 50, "عدد النقط تحت الهدف اللي لسه بيتحسب «قريب».")
    # answered in time: the corrective actions of the branches, their managers and the departments («الاعتماد»)
    ontime_good = _num("«في وقتها» أخضر من", 80, 1, 100, "ده كمان الهدف المكتوب في صفحة «الاعتماد».")
    ontime_mid = _num("«في وقتها» أصفر من", 50, 0, 100, "أقل من كده = أحمر.")
    # how much of a supplier's goods is rejected (the less the better)
    reject_good = _num("نسبة رفض المورد: أخضر لحد", 10, 0, 100, "لحد النسبة دي = المورد كويس.")
    reject_mid = _num("نسبة رفض المورد: أصفر لحد", 25, 1, 100, "أكتر من كده = أحمر.")
    # the working week and night visits
    weekend = models.JSONField("أيام الإجازة", default=_weekend, blank=True,
                               help_text="الأيام دي مش بتتحسب في مدد الاعتماد لما «أيام العمل بس» تكون شغالة.")
    night_from = _num("الزيارة الليلية من الساعة", 20, 0, 23, "بنظام 24 ساعة: 20 = 8 بالليل.")
    night_to = _num("لحد الساعة", 3, 0, 23)
    # photos
    photos_item = _num("أقصى صور للبند في التقرير", 5, 1, 30)
    photos_action = _num("أقصى صور للإجراء التصحيحي", 3, 1, 30)
    photos_complaint = _num("أقصى صور للشكوى", 6, 1, 30)
    photos_supplier = _num("أقصى صور لتقييم المورد", 10, 1, 30)
    photos_report = _num("صور كل مشكلة في تقرير الفترة", 6, 1, 30, "آخر الصور اللي بتظهر لكل مشكلة في التقرير والـPDF.")
    image_side = _num("أطول ضلع للصورة (بكسل)", 1600, 400, 4000, "الصور بتصغر للمقاس ده قبل ما تتحفظ.")
    upload_mb = _num("أكبر صورة ممكن تترفع (ميجا)", 20, 1, 100)
    image_quality = _num("جودة الصورة (%)", 75, 30, 95, "أعلى = أوضح ومساحة أكبر.")
    # videos (complaints only)
    videos_complaint = _num("أقصى فيديوهات للشكوى", 1, 0, 10, "0 = مفيش رفع فيديو في الشكوى خالص.")
    video_mb = _num("أكبر فيديو ممكن يترفع (ميجا)", 50, 1, 250, "الفيديو بيتحفظ زي ما هو من غير تصغير.")
    video_kinds = models.JSONField("أنواع الفيديو المسموحة", default=_video_kinds, blank=True)
    # the phone's location
    geo_accuracy_m = _num("أقل دقة تثبت إنه بره الفرع (متر)", 300, 20, 5000,
                          "لو دقة الموبايل أسوأ من كده مش بنقول إنه كان بره الفرع.")
    geo_stale_min = _num("من غير مكان لمدة (دقيقة)", 10, 1, 240,
                         "في الشيفت ومفيش مكان وصل المدة دي = البرنامج مقفول أو الموقع مقفول.")
    geo_same_place_m = _num("فروع في نفس المكان لو المسافة أقل من (متر)", 30, 0, 1000)
    online_minutes = _num("متصل لو فتح البرنامج من آخر (دقيقة)", 3, 1, 60)
    # the visit plan and company-wide analysis
    plan_days = _num("الالتزام بالخطة عن آخر (يوم)", 28, 7, 365)
    problem_branches = _num("مشكلة على مستوى الشركة لو في فروع على الأقل", 3, 2, 50)
    procedure_rate = _num("مشكلة إجراءات لو في نسبة زيارات (%)", 50, 1, 100,
                          "لو المشكلة في النسبة دي من الزيارات أو أكتر يبقى السبب في الإجراء، وأقل = تدريب.")
    dashboard_period = models.CharField("فترة اللوحة لما تتفتح", max_length=10, default="month")
    analysis_period = models.CharField("فترة التحليل لما يتفتح", max_length=10, default="180")
    analysis_top = _num("عدد البنود في قوايم التحليل", 10, 3, 50)
    # «متابعة الإجراءات التصحيحية» on the dashboard (capa_follow.py)
    dash_capa = models.BooleanField("متابعة الإجراءات التصحيحية في اللوحة", default=True,
                                    help_text="جزء في لوحة المتابعة بيبيّن كل فرع بيرد على الإجراءات وفي ميعادها ولا لأ.")
    dash_capa_rows = _num("عدد الفروع في متابعة الإجراءات", 10, 3, 100, "الأضعف الأول.")
    dash_days = _num("كارد «اتعمل ولا لأ»: آخر كام يوم (أو أسبوع) يظهروا", 31, 7, 366,
                     "المربعات اللي تظهر لكل فرع. لو الفترة أطول، العدد بيفضل محسوب على الفترة كلها.")
    dash_order = models.JSONField("ترتيب أجزاء لوحة المتابعة", default=_dash_order, blank=True)
    # the main menu (main_menu.py)
    menu_order = models.JSONField("ترتيب أيقونات القايمة", default=_menu_order, blank=True)
    MENU_PHONE = [(3, "3"), (4, "4"), (5, "5"), (6, "6"), (0, "كل الأيقونات")]
    menu_phone = models.PositiveSmallIntegerField("عدد الأيقونات تحت على الموبايل", default=4, choices=MENU_PHONE,
                                                  help_text="الباقي بيدخل في «المزيد». على الكمبيوتر كلهم بيظهروا.")
    menu_own = models.BooleanField("كل واحد يقدر يرتب القايمة لنفسه", default=True,
                                   help_text="من القايمة اللي تحت اسمه. لو مقفولة: ترتيب الشركة ماشي على الكل.")
    capa_suggestions = _num("اقتراحات الإجراء التصحيحي", 6, 0, 20, "عدد الاقتراحات من إجراءات اتقبلت قبل كده.")
    # complaints next to the quality visits (complaints/visits.py)
    complaint_days = _num("شكاوى الفرع اللي تظهر في الزيارة: آخر (يوم)", 30, 0, 365,
                          "بتظهر في صفحة الزيارة وفي التقييم الجديد، والبنود المرتبطة بيها بتتعلّم. 0 = مقفولة.")
    # «الفروع اللي محتاجة زيارة» on the visit plan (plan_priority.py): how much each reason weighs
    plan_suggest = _num("عدد الفروع المقترحة في خطة الزيارات", 5, 0, 50, "الأحوج الأول. 0 = من غير اقتراحات.")
    # «الخطة المقترحة للأسبوع» (plan_week.py)
    plan_per_branch = _num("الخطة المقترحة: زيارات لكل فرع في الأسبوع", 2, 1, 7)
    plan_per_day = _num("الخطة المقترحة: زيارات لكل مشرف في اليوم", 1, 1, 10)
    plan_w_recurring = _num("وزن كل مشكلة متكررة", 3, 0, 20)
    plan_w_complaint = _num("وزن كل شكوى", 2, 0, 20)
    plan_w_grade = _num("وزن كل 10% ناقصين من آخر درجة", 2, 0, 20)
    plan_w_days = _num("وزن كل أسبوع من غير زيارة", 1, 0, 20)
    # «صانع التقارير»
    builder_sources = models.JSONField("البيانات اللي تتاخد في صانع التقارير", default=_builder_sources, blank=True)
    builder_days = _num("فترة صانع التقارير لما يتفتح (يوم)", 30, 1, 730)
    builder_rows = _num("أقصى صفوف يقراها التقرير", 50000, 1000, 500000,
                        "لو البيانات أكتر من كده التقرير بيتقطع ويقولك تضيّق الفلاتر.")
    builder_pdf_rows = _num("أقصى صفوف في ملف الـ PDF", 2000, 100, 20000,
                            "الـ PDF بياخد من السيرفر وقت أكتر بكتير من الإكسيل. الباقي في ملف الإكسيل.")
    builder_screen = _num("الصفوف اللي تظهر في الصفحة", 200, 20, 2000, "الباقي في ملف الإكسيل.")
    builder_chart = _num("أعمدة الرسم البياني", 15, 3, 50)
    # the PDF and Excel reports of the reports list (quality/exports/)
    export_background = models.BooleanField(
        "تجهيز تقارير PDF والإكسيل في الخلفية", default=True,
        help_text="التقرير بيتجهز على السيرفر والشخص يكمل شغله، وأول ما يجهز يوصله تنبيه. لو مقفولة: بيستنى لحد ما يجهز.")
    export_parallel = _num("عدد التقارير اللي بتتجهز في نفس الوقت", 1, 1, 6,
                           "الباقي بيستنى دوره. أكتر = أسرع للناس، بس السيرفر بيتعب أكتر.")
    export_keep_days = _num("التقرير الجاهز يفضل موجود (يوم)", 7, 1, 90, "بعدها الملف بيتمسح لوحده.")
    export_stuck_min = _num("يتحسب إنه وقف لو بيتجهز أكتر من (دقيقة)", 20, 2, 240,
                            "زي لو السيرفر اتقفل وهو بيجهزه: بيتقال للشخص إنه محصلش ويطلبه تاني.")
    export_reports = _num("أقصى عدد تقارير في الملف الواحد", 5000, 100, 100000,
                          "لو الفترة فيها أكتر من كده بيتقال للشخص يقصّر الفترة أو يختار فرع.")
    export_waiting = _num("أقصى عدد ملفات مستنية للشخص الواحد", 5, 1, 50,
                          "علشان شخص واحد ميأخرش الباقي. بعدها بيستنى لحد ما واحد منهم يجهز.")
    # opening pages with no connection (offline_visits.py)
    offline_visits = _num("عدد الزيارات المحفوظة على الموبايل", 10, 0, 50,
                          "الزيارات اللي الشخص فتحها أو عملها الأول، وبعدها أحدث زيارات يقدر يشوفها. 0 = مقفولة.")
    offline_capa = _num("صفحات الإجراء التصحيحي المحفوظة على الموبايل", 5, 0, 20,
                        "الإجراءات المطلوبة من الشخص بتتفتح من غير نت، والكلام والصور بيستنوا على الموبايل ويترفعوا لوحدهم لما "
                        "النت يرجع. 0 = مقفولة.")
    offline_hours = _num("النسخ المحفوظة تتجدد كل (ساعة)", 6, 1, 168,
                         "وكمان الزيارة اللي بتتفتح والنت شغال نسختها بتتجدد على طول.")
    offline_days = _num("المحفوظ على الموبايل يتمسح بعد (يوم)", 14, 1, 90,
                        "نسخ الزيارات اللي متجددتش، والمسودات اللي محدش كمّلها. اللي مستني يترفع مش بيتمسح.")
    # the page shown while a new version is installed (updating.py)
    update_title = models.CharField("عنوان رسالة التحديث", max_length=60, default="جاري تحديث البرنامج",
                                    help_text="بتظهر للناس بدل صفحة الخطأ لحد ما التحديث يخلص.")
    update_text = models.CharField("الكلام اللي تحت العنوان", max_length=200,
                                   default="دقيقة أو اتنين والبرنامج يرجع. الصفحة هتفتح لوحدها، مش محتاج تعمل حاجة.")
    update_sent_text = models.CharField(
        "لو كان بيحفظ حاجة وقت التحديث", max_length=200,
        default="اللي كنت بتحفظه لسه ماوصلش. لما البرنامج يرجع هيظهر زرار يرجّعك للصفحة، راجعها واحفظ تاني.",
        help_text="بيظهر مكان الكلام اللي فوق للي داس حفظ أو إرسال والبرنامج بيتحدّث.")
    update_seconds = _num("الصفحة تجرّب تفتح كل (ثانية)", 5, 2, 60)
    # «الأخطاء» (quality/errors/)
    errors_keep_days = _num("الخطأ اللي محصلش تاني يتمسح بعد (يوم)", 90, 7, 730)
    # the server's limits (warning, danger) per reading
    server_limits = models.JSONField("حدود موارد الجهاز", default=_server_limits, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "الإعدادات العامة"
        verbose_name_plural = "الإعدادات العامة"

    @classmethod
    def get(cls):
        return cls.objects.order_by("pk").first() or cls.objects.create()
