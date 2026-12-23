"""«صانع التقارير»: the data of the reports (quality, maintenance, visits and every report type added): one row per
report, one row per rated item, and one row per corrective action. Only the reports this person may open
(`permissions.scope_reports`), the same as the reports list."""
from django.db.models import Count, F, FloatField, Q, Sum
from django.db.models.functions import Cast, NullIf

from ..general import GRADE_WORDS, grade
from ..models import LOCATION_TYPES, VISIT_STATUSES, CorrectiveAction, Evaluation, EvaluationLine, report_types
from ..permissions import can, kinds_seen, scope_reports
from .fields import Field, Source


def _kinds(user):
    """The report types this person may see, for the «التقرير» filter."""
    types = report_types()
    return [(k, types[k].name) for k in kinds_seen(user) if k in types]


def _sees_reports(user):
    return bool(kinds_seen(user))


def _grade_of(row):
    return GRADE_WORDS.get(grade(row.get("pct")), "")


def _float(path):
    return Cast(F(path), FloatField())


# ── one row per report ─────────────────────────────────────────────────────────────────────────────────────────

def _reports(user):
    """The reports with their percentage (score / max score of their items) and how many items had a problem."""
    # the branch's items only: another department's (quality/owned/) aren't counted in the branch's percentage
    mine = Q(lines__department__isnull=True)
    score = Sum(_float("lines__max_score") * _float("lines__rating") / _float("lines__out_of"), filter=mine)
    return (scope_reports(user, Evaluation.objects.all())
            .annotate(pct=score * 100.0 / NullIf(Sum(_float("lines__max_score"), filter=mine), 0.0),
                      problems=Count("lines", filter=Q(lines__problem=True))))


REPORTS = Source(
    "evaluations", "التقارير", "📋", "كل تقرير في صف: الجودة والصيانة والزيارات وأي تقرير متضاف، بنسبته ودرجته",
    [
        Field("kind", "التقرير", "choice", choices=_kinds, default=True),
        Field("branch", "الفرع", "pick", path="branch__name", default=True),
        Field("branch_type", "نوع الفرع", "choice", path="branch__type", choices=LOCATION_TYPES),
        Field("date", "التاريخ", "date", default=True),
        Field("night", "زيارة ليلية", "bool", words=("ليلية", "نهارية")),
        Field("status", "الحالة", "choice", choices=VISIT_STATUSES),
        Field("by", "عمله", "pick", path="created_by__first_name", default=True),
        Field("pct", "النسبة %", "pct", default=True),
        Field("grade", "الدرجة", "text", compute=_grade_of, needs=("pct",)),
        Field("problems", "بنود فيها مشكلة", "num", default=True),
        Field("notes", "ملاحظات", "text"),
        Field("distance", "اتحفظ على بعد (متر)", "num", path="geo_distance_m",
              allowed=lambda u: can(u, "geo.view")),
    ],
    rows=_reports, may=_sees_reports, date="date", branch="branch")


# ── one row per rated item ─────────────────────────────────────────────────────────────────────────────────────

def _lines(user):
    seen = scope_reports(user, Evaluation.objects.all())
    return (EvaluationLine.objects.filter(evaluation__in=seen)
            .annotate(pct=_float("rating") * 100.0 / NullIf(_float("out_of"), 0.0)))


LINES = Source(
    "lines", "بنود التقارير", "✅", "كل بند اتقيّم في صف: تقييمه ونسبته ولو كان مشكلة، عشان تعرف أكتر البنود اللي بتقع",
    [
        Field("kind", "التقرير", "choice", path="evaluation__kind", choices=_kinds),
        Field("branch", "الفرع", "pick", path="evaluation__branch__name", default=True),
        Field("branch_type", "نوع الفرع", "choice", path="evaluation__branch__type", choices=LOCATION_TYPES),
        Field("date", "التاريخ", "date", path="evaluation__date", default=True),
        Field("by", "عمله", "pick", path="evaluation__created_by__first_name"),
        Field("section", "القسم", "pick", default=True),
        Field("item", "البند", "text", path="item_name", default=True),
        Field("rating", "التقييم", "pick", path="label", default=True),
        Field("pct", "نسبة البند %", "pct"),
        Field("problem", "مشكلة", "bool", default=True, words=("مشكلة", "مفيش مشكلة")),
        Field("critical", "بند حرج", "bool", words=("بند حرج", "مش حرج")),
        Field("value", "القراءة", "num"),
        Field("note", "الملاحظة", "text"),
    ],
    rows=_lines, may=_sees_reports, date="date", branch="evaluation__branch")


# ── one row per corrective action ──────────────────────────────────────────────────────────────────────────────

def _actions(user):
    seen = scope_reports(user, Evaluation.objects.all())
    return CorrectiveAction.objects.filter(evaluation__in=seen)


ACTIONS = Source(
    "actions", "الإجراءات التصحيحية", "🛠", "كل إجراء تصحيحي على بند في صف: السبب والإجراء والمسؤول والميعاد والمراجعة",
    [
        Field("kind", "التقرير", "choice", path="evaluation__kind", choices=_kinds),
        Field("branch", "الفرع", "pick", path="evaluation__branch__name", default=True),
        Field("date", "تاريخ التقرير", "date", path="evaluation__date", default=True),
        Field("section", "القسم", "pick", path="line__section"),
        Field("item", "البند", "text", path="line__item_name", default=True),
        Field("answer", "نوع الرد", "choice", choices=CorrectiveAction.ANSWERS),
        Field("cause", "السبب", "text", default=True),
        Field("root_cause", "السبب الجذري", "text"),
        Field("immediate", "الإجراء الفوري", "text", default=True),
        Field("preventive", "الإجراء الوقائي", "text"),
        Field("picked_dept", "الإدارة المسؤولة", "pick", path="picked_dept__name"),
        Field("dept_reason", "أسباب إنها تخص الإدارة", "text"),
        Field("owner", "المسؤول", "pick", default=True),
        Field("due", "موعد التنفيذ", "date"),
        Field("review", "المراجعة", "choice", choices=CorrectiveAction.REVIEWS, default=True),
        Field("dispute", "الاعتراض", "choice", choices=CorrectiveAction.DISPUTES),
    ],
    rows=_actions, may=_sees_reports, date="date", branch="evaluation__branch")
