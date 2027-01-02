"""What the users page («المستخدمين») says each person is doing, by the page they have open.

Every page of the app (a named URL in `quality/urls.py`) must be in one of the two lists below:

- `PAGES`: a page someone stays on → the short text shown under their name («متصل دلوقتي — …»).
- `ACTIONS`: a button or a background call (delete, save, a file the page fetches …) that sends the person
  straight back to a page. It shows nothing: the page they land on sets the text.

A test (`test_presence_labels.py`) fails when a page is in neither, so a new page can't fall back to the
generic «بيستخدم البرنامج» unnoticed. A few pages name the branch too (the new report, a report, a complaint):
that is in `presence.describe`.
"""

# Text shown when a page is somehow in neither list (it shouldn't happen: the test checks it).
UNKNOWN = "بيستخدم البرنامج"

PAGES = {
    # reports (quality, maintenance, visits …)
    "dashboard": "على اللوحة",
    "quick_search": "بيدوّر على حاجة في البرنامج",
    "dashboard_details": "بيشوف تفاصيل رقم في اللوحة",
    "list": "بيتصفح التقييمات",
    "capa": "في الإجراء التصحيحي",
    "critical_line": "بيشوف بند حرج",
    "approvals": "بيتابع الاعتماد وبنود الإدارات",
    "approval_settings": "في إعدادات الاعتماد",
    "cause_types": "بيظبط أنواع الأسباب",
    "trash": "في المحذوفات",
    "report_pdf": "بيطلع تقرير PDF",
    "report_xlsx": "بيطلع تقرير إكسيل",
    "exports": "في «تقاريري» (PDF والإكسيل)",
    "export_file": "بيفتح تقرير جاهز",
    "plan": "في خطة الزيارات",
    "analysis": "في تحليل البنود",
    "builder": "في صانع التقارير",
    "builder_xlsx": "بيطلع تقرير إكسيل من صانع التقارير",
    "builder_pdf": "بيطلع تقرير PDF من صانع التقارير",
    "readings": "بيتابع القراءات",
    "early_warnings": "بيتابع الإنذار المبكر",
    "claims": "بيتصفح البلاغات",
    "claim_new": "بيفتح بلاغ جديد",
    "claim_detail": "بيشوف بلاغ",
    "claim_batch": "بيشوف بلاغ مجمع",
    "maint": "بيوجّه مشاكل الصيانة",
    "maint_pdf": "بيطلع تقرير الصيانة PDF",
    "bakery": "بيراجع أوردرات العيش",
    "bakery_make": "بيشوف المطلوب من الفرن",
    "bakery_pdf": "بيفتح تقرير الفرن PDF",
    "stockouts": "بيتابع لاست المنتجات",
    "stoppages": "بيتابع توقف العمل",
    "stoppage_edit": "بيعدّل توقف عن العمل",
    "digests": "في التقرير الأسبوعي",
    "digest_file": "بيقرا التقرير الأسبوعي",
    "monthly": "في التقرير الشهري",
    "monthly_file": "بيقرا التقرير الشهري",
    "monthly_summaries": "بيراجع ملخص الشهر",
    # complaints
    "complaints": "بيتصفح الشكاوى",
    "complaint_dashboard": "على لوحة الشكاوى",
    "complaint_new": "بيسجّل شكوى",
    "complaint_detail": "بيشوف شكوى",
    "complaint_edit": "بيعدّل شكوى",
    # suppliers
    "suppliers": "بيتصفح تقييمات الموردين",
    "supplier_new": "بيقيّم مورد",
    "supplier_detail": "بيشوف تقييم مورد",
    "supplier_edit": "بيعدّل تقييم مورد",
    # legal affairs
    "legal": "في الشئون القانونية",
    "legal_new": "بيسجّل محضر",
    "legal_detail": "بيشوف محضر",
    "legal_edit": "بيعدّل محضر",
    # people and the organisation
    "users": "في صفحة المستخدمين",
    "user_new": "بيضيف مستخدم",
    "user_edit": "في صفحة المستخدمين",
    "user_share": "بيبعت بيانات دخول لمستخدم",
    "substitutes": "في بديل الإجازات",
    "org": "في الهيكل التنظيمي",
    "team": "بيتابع فريقه",
    "live_map": "بيتابع خريطة الفريق",
    "job_new": "بيضيف وظيفة",
    "job_edit": "في الهيكل التنظيمي",
    "department_new": "بيضيف إدارة",
    "department_board": "بيتابع لوحة إدارة",
    "department_edit": "في الهيكل التنظيمي",
    "invite": "بيفعّل حسابه",
    "password_change": "بيغيّر كلمة السر",
    "passkeys": "بيظبط الدخول بالبصمة",
    "menu_order": "بيرتب القايمة بتاعته",
    # settings
    "settings": "في الإعدادات",
    "setup": "في الفروع والبنود",
    "general_settings": "في الإعدادات العامة",
    "alert_settings": "في إعدادات التنبيهات",
    "complaint_settings": "في إعدادات الشكاوى",
    "early_settings": "في إعدادات الإنذار المبكر",
    "absent_settings": "في إعدادات الحسابات الغايبة",
    "spelling_settings": "في إعدادات تصحيح الكتابة",
    "stoppage_settings": "في إعدادات توقف العمل",
    "stockout_settings": "في إعدادات لاست المنتجات",
    "guide_settings": "في إعدادات فيديوهات الشرح",
    "guide_new": "بيضيف فيديو شرح",
    "guide_edit": "بيعدّل فيديو شرح",
    "guide_watched": "بيشوف مين اتفرج على فيديوهات الشرح",
    "claim_settings": "في إعدادات البلاغات",
    "bakery_settings": "في إعدادات أوردرات العيش",
    "bakery_schedule": "في الجدول الثابت للعيش",
    "claim_policy": "في خطوات اعتماد البلاغات",
    "supplier_data": "في إعدادات الموردين",
    "legal_settings": "في إعدادات الشئون القانونية",
    "hr_settings": "في إعدادات الربط مع الـHR",
    "targets": "في أهداف الفروع والأقسام",
    "security": "في إعدادات الأمان",
    "server": "بيتابع السيرفر",
    "syslog": "في سجل النظام",
    "errors": "بيراجع أخطاء البرنامج",
    # the rest
    "notifications": "بيقرا التنبيهات",
    "notification_kinds": "بيظبط إشعارات الموبايل",
    "offline_page": "بيشوف المحفوظ على الموبايل",
    "help": "بيقرا شرح النظام",
    "guides": "في فيديوهات الشرح",
    "privacy": "بيقرا سياسة الخصوصية",
    "api_docs": "في صفحة الـAPI",
}

ACTIONS = {
    "offline_visits", "offline_capa",   # the phone asking which visits and actions to keep for opening with no connection
    "todo_bar",   # an open page asking for «مطلوب منك» again, when something new came
    "export_start", "export_status",   # asking for a PDF / Excel made in the background, and the page asking if it's ready
    "home",   # sends the person to their own start page
    "builder_save", "builder_delete",   # «صانع التقارير»: saving / deleting a saved report
    # buttons on a report
    "evaluation_change_date", "evaluation_night", "evaluation_delete", "evaluation_restore", "evaluation_purge",
    "undo",   # «تراجع» on the message after a delete (undo.py)
    "deleted_restore", "deleted_purge",   # the trash's buttons for everything else deleted
    "evaluation_decide", "line_photo_delete",
    # the corrective action page saves one item, one photo or the owner and date of all items as it is written
    "capa_item_save", "capa_photo_add", "capa_late_photo", "capa_shared", "dept_item_answer", "capa_verify",
    "owned_item_send", "owned_item_review",   # «بنود الإدارات»: the department sends its action, the review
    "dept_items", "owned_items",   # the old «بنود الإدارات» pages: they send to «الاعتماد»
    # buttons on a complaint, a supplier report, a person or a job
    "complaint_delete", "complaint_photo_delete", "complaint_video_delete",
    "complaint_lookup",   # the complaint form asks it for the customer's earlier complaints
    "hr_sync_now",   # reading the employees from the HR system now
    "spelling_check", "spelling_try",   # a form asking for the spelling of what was typed; trying the services' keys
    "supplier_delete", "legal_delete", "user_delete", "user_toggle", "user_invite", "job_delete",
    "claim_act", "claim_batch_act", "claim_delete",   # a claim's buttons: approving, maintenance's answer, the branch's confirmation, deleting it
    "stoppage_bar",   # an open page asking for the bar of the places that stopped working
    "stockout_bar",   # an open page asking for the bar of the products that ran out
    "stoppage_add", "stoppage_back", "stoppage_delete",   # a branch or the call centre stopped, it works again, a mistake deleted
    "stockout_report", "stockout_past", "stockout_back", "stockout_delete",   # a product ran out, one from before, it is back, deleted
    "maint_sort",   # saving which maintenance problems are structural and which are inside the branch
    "bakery_save",   # a branch saving its quantities of an order
    "department_delete",
    "department_boards",   # sends the person to their department's board
    # notifications and phone alerts
    "notification_open", "notification_action", "notifications_bulk",
    "push_key", "push_subscribe", "push_unsubscribe", "push_test",
    # signing in with a finger or a face: the page's script calls these
    "passkey_login_options", "passkey_login", "passkey_options", "passkey_add", "passkey_remove",
    "alert_save", "error_fixed",
    "guide_seen", "guide_hide", "guide_delete", "guide_remind",   # an explainer video: where the person stopped, its card closed, deleting it, the reminder
}
