"""The alert of «الأخطاء» (quality/errors/)."""
from ..alerts.registry import Alert

PARTS = [{
    "key": "errors", "title": "أخطاء البرنامج", "icon": "🐞",
    "help": "لما حاجة تعطل في البرنامج نفسه، علشان تتصلّح قبل ما الناس تشتكي.",
    "view": "server.view", "edit": "admin", "who": [("admins", "مديرين النظام")], "jobs": True,
    "page": "errors", "page_label": "الأخطاء",
    "alerts": [
        Alert("new", "خطأ جديد", "أول مرة يحصل الخطأ، ولو رجع بعد ما اتعلّم «اتصلّح»",
              "⚠️ خطأ في البرنامج: {الخطأ} ({الصفحة})",
              [("الخطأ", "نوع الخطأ"), ("الصفحة", "الصفحة اللي حصل فيها")], to=["admins"]),
    ],
}]
