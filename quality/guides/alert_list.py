"""The alert of «فيديوهات الشرح»; changed from its settings page (quality/alerts/)."""
from ..alerts.registry import Alert

ALERTS = [
    Alert("remind", "تذكير باللي لسه متفرجش", "لما تدوس «ابعت تذكير» في صفحة «مين اتفرج»",
          "🎬 لسه فاضل تتفرج على فيديو «{الفيديو}»، مدته {المدة} دقيقة.",
          [("الفيديو", "اسم فيديو وظيفته"), ("المدة", "طول الفيديو")], who="كل واحد لسه متفرجش على فيديو وظيفته"),
]

PARTS = [{
    "key": "guides", "title": "فيديوهات الشرح", "icon": "🎬",
    "help": "تذكير الناس بفيديو الشرح بتاع وظيفتهم.",
    "view": "guide_settings.edit", "edit": "guide_settings.edit",
    "who": [], "jobs": False,
    "page": "guide_settings", "page_label": "فيديوهات الشرح",
    "alerts": ALERTS,
}]
