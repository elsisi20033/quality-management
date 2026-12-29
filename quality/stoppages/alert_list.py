"""The alerts of «توقف العمل» and who may get them; changed from its settings page (quality/alerts/)."""
from ..alerts.registry import Alert

WHO = [("see", "كل اللي يقدروا يشوفوا توقف المكان ده")]
PLACE = ("المكان", "الفرع، أو الكول سنتر")
REASON = ("السبب", "سبب التوقف")

ALERTS = [
    Alert("started", "مكان وقف عن العمل", "أول ما يتسجل إن فرع أو الكول سنتر وقف",
          "⏸ {المكان} واقف عن العمل من {الوقت}. السبب: {السبب}.",
          [PLACE, ("الوقت", "واقف من إمتى"), REASON], to=["see"]),
    Alert("ended", "المكان رجع يشتغل", "أول ما حد يدوس «رجع يشتغل»",
          "▶️ {المكان} رجع يشتغل. كان واقف {المدة}. السبب: {السبب}.",
          [PLACE, ("المدة", "كان واقف قد إيه"), REASON], to=["see"]),
]

PARTS = [{
    "key": "stoppages", "title": "توقف العمل", "icon": "⏸",
    "help": "كل واحد بيوصله اللي مسموحله يشوفه بس، واللي عمل الخطوة بنفسه مبيوصلوش تنبيه بيها. توقف قديم اتسجل بعد ما خلص مبيبعتش تنبيه.",
    "view": "stoppage_settings.edit", "edit": "stoppage_settings.edit", "who": WHO, "jobs": True,
    "page": "stoppage_settings", "page_label": "توقف العمل",
    "alerts": ALERTS,
}]
