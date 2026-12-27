"""The alert of «أوردرات العيش» and who may get it; changed from its settings page (quality/alerts/)."""
from ..alerts.registry import Alert

WHO = [("bakery", "مسؤول الفرن (اللي عنده صلاحية «الفرن: المطلوب إنتاجه»)")]

ALERTS = [
    Alert("make", "المطلوب إنتاجه في الفرن", "أول ما الديدلاين بتاع الأوردر يوصل، لو فيه كميات مطلوبة",
          "🍞 أوردر {الأوردر} ({اليوم}) اتقفل. المطلوب إنتاجه: {الكميات}. تقرير PDF بكمية كل فرع جاهز.",
          [("الأوردر", "ميعاد الأوردر، زي 6 صباحا"), ("اليوم", "يوم الأوردر"),
           ("الكميات", "إجمالي كل نوع عيش للفروع كلها"), ("الديدلاين", "الساعة اللي الأوردر اتقفل فيها")],
          to=["bakery"]),
]

PARTS = [{
    "key": "bakery", "title": "أوردرات العيش", "icon": "🍞",
    "help": "التنبيه بيوصل بعد الديدلاين على طول، وبيفتح تقرير PDF بكمية كل فرع (أو الصفحة، من «التشغيل»).",
    "view": "bakery_settings.edit", "edit": "bakery_settings.edit", "who": WHO, "jobs": True,
    "page": "bakery_settings", "page_label": "أوردرات العيش",
    "alerts": ALERTS,
}]
