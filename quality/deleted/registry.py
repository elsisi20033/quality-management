"""Which data is kept in «المحذوفات» when it is deleted, and which isn't (and why).

Every model of the app must be in one of the two lists below. A test (`test_deleted.py`) fails when a model is in
neither, so a new kind of data can't be deleted without showing up in «المحذوفات» unnoticed.

- `KEPT`: deleting one keeps a copy (with everything deleted with it) that a system admin can restore.
  The text is what it is called on the trash page.
- `NOT_KEPT`: deleting one keeps nothing, with the reason. Still, when one goes *with* a kept thing (a user's
  shifts, a branch's notifications …) it is in that thing's copy and comes back with it.
"""

# "app_label.ModelName": what it is called
KEPT = {
    "auth.User": "مستخدم",
    "quality.Role": "وظيفة",
    "quality.Department": "إدارة",
    "quality.Delegation": "بديل إجازة",
    "quality.ApiToken": "مفتاح API",
    "quality.Branch": "فرع",
    "quality.Item": "بند",
    "quality.RatingScale": "طريقة تقييم",
    "quality.ReportType": "نوع تقرير",
    "quality.ApprovalPolicy": "إعدادات اعتماد",
    "quality.PlannedVisit": "زيارة في الخطة",
    "quality.Target": "هدف",
    "quality.LinePhoto": "صورة في تقرير",
    "quality.CorrectiveAction": "إجراء تصحيحي",
    "quality.DeptAction": "إجراء بند مسؤولية إدارة",
    "quality.CauseType": "نوع سبب (الإجراء التصحيحي)",
    "quality.MonthlySummary": "ملخص شهري لفرع",
    "quality.ActionPhoto": "صورة إجراء تصحيحي",
    "quality.Product": "منتج",
    "quality.Supplier": "مورد",
    "quality.RejectReason": "سبب رفض / ملاحظة قبول",
    "quality.SupplierReport": "تقييم مورد",
    "quality.SupplierPhoto": "صورة تقييم مورد",
    "quality.Complaint": "شكوى عميل",
    "quality.ComplaintDeptAction": "إجراء إدارة على شكوى",
    "quality.ComplaintReply": "متابعة على شكوى",
    "quality.ComplaintPhoto": "صورة شكوى",
    "quality.ComplaintVideo": "فيديو شكوى",
    "quality.ComplaintOption": "اختيار في الشكاوى",
    "quality.ComplaintResponsible": "مسؤول (شكاوى)",
    "quality.ComplaintType": "نوع مشكلة (شكاوى)",
    "quality.ComplaintCause": "سبب أولي (شكاوى)",
    "quality.Claim": "بلاغ",
    "quality.ClaimPhoto": "صورة بلاغ",
    "quality.ClaimUrgency": "درجة استعجال (البلاغات)",
    "quality.ClaimStaffProblem": "نوع مشكلة عمالة (البلاغات)",
    "quality.MaintenanceType": "نوع صيانة",
    "quality.BreadType": "نوع عيش",
    "quality.BakeryRound": "ميعاد أوردر عيش",
    "quality.BreadStanding": "كمية في جدول العيش الثابت",
    "quality.MenuProduct": "منتج في المنيو",
    "quality.ProductGroup": "مجموعة منتجات",
    "quality.Stockout": "تبليغ منتج خلصان",
    "quality.SavedReport": "تقرير محفوظ (صانع التقارير)",
    "quality.LegalCase": "محضر",
    "quality.LegalPenalty": "عقوبة (المحاضر)",
    "quality.LegalEnding": "نهاية حكم من غير عقوبة (المحاضر)",
}

# "app_label.ModelName": why deleting it keeps nothing
NOT_KEPT = {
    "quality.Evaluation": "التقارير ليها المحذوفات بتاعتها (deleted_at)، والمسح النهائي منها مبيرجعش",
    "quality.EvaluationLine": "جزء من التقرير، وتعديلاته في سجل تعديلات التقرير",
    "quality.EvaluationChange": "سجل تعديلات التقرير، بيتمسح معاه بس",
    "quality.ItemScope": "درجة البند لكل نوع فرع: بتتكتب من جديد مع كل حفظ لجدول البنود",
    "quality.Profile": "بيتمسح مع المستخدم بس (وبيرجع معاه)",
    "quality.Shift": "الورديات مبتتمسحش بإيد، بتتمسح مع المستخدم بس",
    "quality.LocationPing": "مكان الموبايل أثناء الوردية: بيتشال لوحده بعد مدة",
    "quality.Notification": "تنبيهات الشخص نفسه، هو اللي بيمسحها",
    "quality.PushKey": "مفتاح إشعارات الموبايل بتاع السيرفر",
    "quality.Passkey": "جهاز بيدخل بالبصمة: مفتاح دخول اتشال ماينفعش يرجع، وصاحبه يضيفه تاني من الجهاز في ثواني",
    "quality.PushSubscription": "اشتراك موبايل في الإشعارات، بيتشال لما الموبايل يبطل يستقبل",
    "quality.ReminderSent": "علامة إن تذكير اتبعت، بتتشال عشان يتبعت تاني",
    "quality.SubmissionReceipt": "إيصال حفظ من الموبايل (عشان الحفظ ميتكررش)",
    "quality.AlertSetting": "مسحه = التنبيه يرجع لإعداده الأصلي",
    "quality.OAuthClient": "ربط Claude: بيتعمل ويتشال لوحده",
    "quality.OAuthCode": "ربط Claude: كود مؤقت",
    "quality.OAuthToken": "ربط Claude: مفتاح مؤقت",
    "quality.DigestSettings": "إعدادات (صف واحد)، مبتتمسحش",
    "quality.MonthlySettings": "إعدادات (صف واحد)، مبتتمسحش",
    "quality.EarlySettings": "إعدادات (صف واحد)، مبتتمسحش",
    "quality.EarlyWarning": "إنذار البرنامج بيعمله ويقفله لوحده، ومحدش بيمسحه (بيرجع مع الفرع)",
    "quality.AbsentSettings": "إعدادات (صف واحد)، مبتتمسحش",
    "quality.AbsentPerson": "قايمة الغايبين: البرنامج بيكتبها ويشيلها لوحده كل كام ساعة",
    "quality.StockoutSettings": "إعدادات (صف واحد)، مبتتمسحش",
    "quality.ClaimSettings": "إعدادات (صف واحد)، مبتتمسحش",
    "quality.BakerySettings": "إعدادات (صف واحد)، مبتتمسحش",
    "quality.BakeryBatch": "أوردر عيش ليوم: البرنامج بيعمله ويقفله لوحده، ومحدش بيمسحه",
    "quality.BreadOrder": "كميات فرع في أوردر عيش: محدش بيمسحها (بترجع مع الفرع)",
    "quality.BreadOrderLine": "كمية نوع في أوردر عيش: محدش بيمسحها (بترجع مع الفرع)",
    "quality.ClaimPolicy": "إعدادات (صف لكل نوع بلاغ)، مبتتمسحش",
    "quality.ClaimBatch": "بيجمع البلاغات اللي اتبعتت سوا بس، والبلاغ نفسه بيتحفظ (وبيرجع مع الفرع)",
    "quality.ClaimEvent": "سجل البلاغ، بيتمسح معاه بس (وبيرجع معاه)",
    "quality.GeneralSettings": "إعدادات (صف واحد)، مبتتمسحش",
    "quality.ComplaintTimeSettings": "إعدادات (صف واحد)، مبتتمسحش",
    "quality.SecuritySettings": "إعدادات (صف واحد)، مبتتمسحش",
    "quality.ReportExport": "ملف تقرير PDF / إكسيل البرنامج جهّزه لحد طلبه، بيتمسح لوحده بعد أيام ويتطلب تاني",
    "quality.WeeklyDigest": "ملف التقرير الأسبوعي، بيتعمل من جديد",
    "quality.MonthlyReport": "ملف التقرير الشهري، بيتعمل من جديد",
    "quality.ComplaintEvent": "سجل الشكوى، بيتمسح معاها بس (وبيرجع معاها)",
    "quality.ClockBeat": "آخر مرة اشتغلت فيها المهام التلقائية، سطر واحد بيتكتب لوحده",
    "quality.ResourceSample": "قراءات السيرفر، بتتشال لوحدها بعد أيام",
    "quality.AppError": "أخطاء البرنامج بيسجلها لوحده، وبتتشال لوحدها بعد مدة",
    "quality.AuditEntry": "سجل النظام نفسه",
    "quality.LoginEvent": "سجل الدخول",
    "quality.PageHit": "سجل الصفحات، بيتشال لوحده بعد أيام",
    "quality.BlockedIP": "منع تلقائي لعنوان لمدة، وفكّه مش مسح لبيانات",
    "quality.DeletedRecord": "المحذوفات نفسها: مسحها من هنا نهائي",
    "auth.Group": "مش مستخدمة في البرنامج (الوظائف هي Role)",
    "auth.Permission": "صلاحيات Django الداخلية، مش مستخدمة في البرنامج",
}


def label_of(model):
    """What a kept model is called, or None when deleting it keeps nothing."""
    return KEPT.get(model._meta.label)
