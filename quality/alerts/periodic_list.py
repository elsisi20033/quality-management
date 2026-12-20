"""The alerts of the weekly report (digest.py) and the monthly report of each branch (monthly.py). Who gets them is
set in each report's own settings."""
from .registry import Alert

PARTS = [
    {"key": "weekly", "title": "التقرير الأسبوعي", "icon": "📊", "help": "",
     "view": "digest.edit", "edit": "digest.edit", "who": [], "jobs": False,
     "page": "digests", "page_label": "التقرير الأسبوعي",
     "alerts": [
         Alert("ready", "التقرير الأسبوعي جاهز", "لما التقرير الأسبوعي يتعمل",
               "📊 التقرير الأسبوعي للإدارة جاهز: أسبوع {من} – {إلى}.",
               [("من", "أول يوم في الأسبوع"), ("إلى", "آخر يوم")], who="الوظايف المختارة في إعدادات التقرير الأسبوعي"),
     ]},
    {"key": "monthly", "title": "التقرير الشهري", "icon": "🗓", "help": "",
     "view": "digest.edit", "edit": "digest.edit", "who": [], "jobs": False,
     "page": "monthly", "page_label": "التقرير الشهري للفروع",
     "alerts": [
         Alert("branch", "تقرير الفرع الشهري جاهز", "لما التقرير الشهري يتعمل: لناس كل فرع",
               "🗓 التقرير الشهري لفرع {الفرع} عن {الشهر} جاهز.", [("الفرع", "الفرع"), ("الشهر", "الشهر")],
               who="وظايف الفروع المختارة في إعدادات التقرير الشهري"),
         Alert("all", "التقارير الشهرية جاهزة", "لما التقرير الشهري يتعمل: للإدارة",
               "🗓 التقارير الشهرية عن {الشهر} جاهزة ({الفروع}).",
               [("الشهر", "الشهر"), ("الفروع", "«فرع …» أو عدد الفروع")],
               who="الوظايف المختارة في إعدادات التقرير الشهري"),
     ]},
]
