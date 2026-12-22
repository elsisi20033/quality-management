"""The yellow strips on top of «الإعدادات»: something is switched on but still missing the data it works with, so it
does nothing and nobody notices."""
from django.urls import reverse


def warnings(user):
    """[{"title", "help", "url"}] for this person (only what they may fix)."""
    from .. import claims
    from ..models import ApprovalPolicy, CauseType, report_types
    from ..permissions import can
    out = []
    if can(user, "approval_settings.edit"):
        asked = ApprovalPolicy.objects.filter(kind__in=list(report_types()), enabled=True, capa=True, cause_types=True)
        if asked.exists() and not CauseType.objects.filter(active=True).exists():
            out.append({"title": "أنواع الأسباب لسه فاضية", "url": reverse("cause_types"),
                        "help": "مدير الفرع مش هيتطلب منه نوع السبب لحد ما تضيفها."})
    if can(user, "claim_settings.edit") and claims.is_missing_department():
        out.append({"title": "البلاغات مستنية تختار إدارة الصيانة", "url": reverse("claim_settings"),
                    "help": "الفروع مش هتقدر تفتح بلاغ لحد ما تختارها، وتعلّم «شغل الصيانة على البلاغات» لوظيفة الصيانة."})
    return out
