"""The pages that can have the button «شرح الصفحة دي»: (key, the page's name). The page's template puts the button in its
place with {% guide_button "key" %}; which video it opens is chosen on the video's settings page."""

PLACES = [
    ("entry", "تسجيل تقرير جديد"),
    ("approvals", "الاعتماد"),
    ("capa", "الإجراء التصحيحي"),
    ("plan", "خطة الزيارات"),
    ("claims", "البلاغات"),
    ("maint", "توجيه وتقرير الصيانة"),
    ("complaints", "شكاوى العملاء"),
    ("bakery", "أوردرات العيش"),
    ("bakery_schedule", "الجدول الثابت للعيش"),
    ("stockouts", "لاست المنتجات"),
    ("suppliers", "تقييم الموردين"),
    ("legal", "الشئون القانونية"),
]
