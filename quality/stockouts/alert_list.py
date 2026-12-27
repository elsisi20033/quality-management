"""The alerts of «المنتجات الخلصانة» and who may get them; changed from its settings page (quality/alerts/)."""
from ..alerts.registry import Alert

WHO = [
    ("bar", "الكول سنتر (اللي الشريط بيظهرلهم)"),
    ("branch", "ناس الفرع (اللي يقدروا يبلّغوا فيه)"),
]
BRANCH = ("الفرع", "الفرع")

ALERTS = [
    Alert("out", "منتج خلص في فرع", "أول ما الفرع يبلّغ إن منتج خلص",
          "⛔ {الفرع}: خلص {المنتجات} من الساعة {الوقت}.",
          [BRANCH, ("المنتجات", "المنتجات اللي خلصت"), ("الوقت", "خلصت من الساعة كام")], to=["bar"]),
    Alert("back", "المنتج اتوفر تاني", "أول ما الفرع يدوس «اتوفر»",
          "✅ {الفرع}: {المنتج} اتوفر تاني. كان خلصان {المدة}.",
          [BRANCH, ("المنتج", "المنتج"), ("المدة", "كان خلصان قد إيه")], to=["bar"]),
]

PARTS = [{
    "key": "stockouts", "title": "المنتجات الخلصانة", "icon": "⛔",
    "help": "كل واحد بيوصله اللي في فروعه بس، واللي عمل الخطوة بنفسه مبيوصلوش تنبيه بيها. الشريط الكبير بيظهر حتى لو التنبيهات دي مقفولة.",
    "view": "stockout_settings.edit", "edit": "stockout_settings.edit", "who": WHO, "jobs": True,
    "page": "stockout_settings", "page_label": "المنتجات الخلصانة",
    "alerts": ALERTS,
}]
