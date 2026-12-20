"""The alerts of the PDF and Excel reports made in the background (quality/exports/): they go to the person who
asked for the report."""
from .registry import Alert

PARTS = [{
    "key": "exports", "title": "تقارير PDF والإكسيل", "icon": "📄",
    "help": "التقرير اللي حد طلبه بيتجهز في الخلفية، وأول ما يجهز يوصله تنبيه.",
    "view": "general.view", "edit": "general.edit", "who": [], "jobs": False,
    "page": "general_settings", "page_label": "الإعدادات العامة",
    "alerts": [
        Alert("ready", "التقرير جاهز", "لما تقرير PDF أو إكسيل حد طلبه يجهز",
              "📄 التقرير جاهز ({النوع}): {التقرير}", [("التقرير", "اسم التقرير"), ("النوع", "PDF أو إكسيل")],
              who="اللي طلب التقرير"),
        Alert("failed", "التقرير محصلش", "لما تقرير PDF أو إكسيل حد طلبه ميعرفش يتجهز",
              "⚠️ التقرير محصلش ({النوع}): {التقرير}. جرّب تطلبه تاني.",
              [("التقرير", "اسم التقرير"), ("النوع", "PDF أو إكسيل")], who="اللي طلب التقرير"),
    ],
}]
