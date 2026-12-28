"""«صانع التقارير»: the data outside the reports: customer complaints, receiving from suppliers and the visit plan.
Each one shows only the rows its own page would show this person (the same `scoped` / plan rules)."""
from django.db.models import Case, DecimalField, Exists, F, FloatField, OuterRef, When
from django.db.models.functions import Cast, NullIf

from ..models import CHARGE_CHOICES, EMPLOYEE_PAYERS, VERIFIED_CHOICES, Evaluation, PlannedVisit
from ..permissions import can
from .fields import Field, Source
from .src_reports import _kinds


# ── customer complaints ────────────────────────────────────────────────────────────────────────────────────────

def _complaints(user):
    from ..complaints.common import scoped
    # what an employee pays himself isn't paid by the company (as models: company_paid)
    return scoped(user).annotate(company_cost=Case(When(charge_to__in=EMPLOYEE_PAYERS, then=0), default=F("comp_cost"),
                                                      output_field=DecimalField()))


def _may_complaints(user):
    return can(user, "complaint.view") or can(user, "complaint.edit") or can(user, "complaint_safety.edit")


def _sees_phone(user):
    from ..complaints.phone import sees_phone
    return sees_phone(user)


def _stage(row):
    """Where the complaint stands, as on its page (Complaint.stage)."""
    if row.get("safety") and row.get("safety_open") is None:
        return "مستنية مشرف الجودة"
    if row.get("capa_required") and not row.get("capa_action"):
        return "مستنية إجراء الفرع"
    if not row.get("feedback"):
        return "مستنية الفيد باك"
    if row.get("root_required") and row.get("verified") != "no" and not (row.get("root_cause") or row.get("root_note")):
        return "مستنية السبب الجذري"
    return "خلصت"


def _joined(row, main, extra):
    """A complaint's main cause (or responsible) and its other ones, in one text."""
    return "، ".join(x for x in [row.get(main), *(row.get(extra) or [])] if x)


COMPLAINTS = Source(
    "complaints", "شكاوى العملاء", "💬", "كل شكوى في صف: نوعها وسببها والمسؤول والتعويض والفيد باك",
    [
        Field("date", "التاريخ", "date", default=True),
        Field("branch", "الفرع", "pick", path="branch__name", default=True),
        Field("phone", "رقم العميل", "text", allowed=_sees_phone),
        Field("customer", "اسم العميل", "text"),
        Field("channel", "طريقة الطلب", "pick"),
        Field("order_no", "رقم الأوردر", "text"),
        Field("type", "نوع المشكلة", "pick", default=True),
        Field("cause", "السبب الأولي", "pick", default=True),
        Field("responsible", "المسؤول", "pick", default=True),
        Field("all_causes", "كل الأسباب", "text", compute=lambda r: _joined(r, "cause", "extra_causes"),
              needs=("cause", "extra_causes")),
        Field("all_responsibles", "كل المتسببين", "text",
              compute=lambda r: _joined(r, "responsible", "extra_responsibles"),
              needs=("responsible", "extra_responsibles")),
        Field("department", "الإدارة المسؤولة", "pick"),
        Field("driver", "اسم المندوب", "pick"),
        Field("details", "تفاصيل الشكوى", "text"),
        Field("action", "الإجراء المتخذ", "pick"),
        Field("reply", "رد العميل", "pick"),
        Field("compensated", "اتعوّض", "bool", default=True, words=("اتعوّض", "ماتعوّضش")),
        Field("comp_type", "نوع التعويض", "pick"),
        Field("comp_cost", "تكلفة التعويض", "num", default=True),
        Field("company_cost", "التعويض اللي اتصرف (من غير اللي على الموظفين)", "num"),
        Field("charge_driver", "موظف الدليفري اللي اتحمّل", "pick"),
        Field("charge_agent", "موظف الكول سنتر اللي اتحمّل", "pick"),
        Field("charge_agent_code", "كود موظف الكول سنتر", "pick"),
        Field("charge_to", "التعويض يتحمّل على", "choice", choices=CHARGE_CHOICES),
        Field("verified", "الشكوى اتأكدت؟", "choice", choices=VERIFIED_CHOICES),
        Field("documented", "موثقة", "bool", words=("موثقة", "مش موثقة")),
        Field("warning", "تنبيه", "bool", words=("فيها تنبيه", "من غير تنبيه")),
        Field("safety", "سلامة غذاء", "bool", words=("سلامة غذاء", "مش سلامة غذاء")),
        Field("feedback", "الفيد باك", "pick"),
        Field("capa_required", "مطلوب إجراء تصحيحي", "bool", words=("مطلوب إجراء تصحيحي", "مش مطلوب")),
        Field("stage", "فين الشكوى", "text", compute=_stage,
              needs=("safety", "safety_open", "capa_required", "capa_action", "feedback", "root_required", "root_cause",
                     "root_note", "verified")),
        Field("by", "سجّلها", "pick", path="created_by__first_name", allowed=lambda u: can(u, "complaint_who.view")),
    ],
    rows=_complaints, may=_may_complaints, date="date", branch="branch")


# ── receiving from suppliers ───────────────────────────────────────────────────────────────────────────────────

def _suppliers(user):
    from ..suppliers import scoped
    return scoped(user).annotate(
        rejected_pct=Cast(F("rejected_qty"), FloatField()) * 100.0 / NullIf(Cast(F("total_qty"), FloatField()), 0.0))


SUPPLIERS = Source(
    "suppliers", "تقييم الموردين", "🚚", "كل استلام في صف: المنتج والمورد والكمية والمرفوض وأسبابه",
    [
        Field("date", "التاريخ", "date", default=True),
        Field("supplier", "المورد", "pick", path="supplier_name", default=True),
        Field("product", "المنتج", "pick", path="product_name", default=True),
        Field("unit", "الوحدة", "pick"),
        Field("total", "الكمية", "num", path="total_qty", default=True),
        Field("rejected", "المرفوض", "num", path="rejected_qty", default=True),
        Field("rejected_safety", "المرفوض (سلامة غذاء)", "num"),
        Field("rejected_quality", "المرفوض (جودة)", "num"),
        Field("rejected_pct", "نسبة المرفوض %", "pct", default=True),
        Field("other_reason", "أسباب أخرى", "text"),
        Field("by", "عمله", "pick", path="created_by__first_name"),
    ],
    rows=_suppliers, may=lambda u: can(u, "supplier.view"), date="date")


# ── the visit plan ─────────────────────────────────────────────────────────────────────────────────────────────

def _plan(user):
    """This person's own planned visits and those of the people they plan for, each with whether its report was
    saved that day (by that person, for that branch)."""
    from ..plans import plannable
    people = [user.pk] + [u.pk for u in plannable(user)]
    done = Evaluation.objects.filter(branch=OuterRef("branch"), date=OuterRef("date"), kind=OuterRef("kind"),
                                     created_by=OuterRef("assignee"))
    return PlannedVisit.objects.filter(assignee__in=people).annotate(done=Exists(done))


PLAN = Source(
    "plan", "خطة الزيارات", "📅", "كل زيارة في الخطة في صف: مين، أنهي فرع، وإمتى، واتعملت في يومها ولا لأ",
    [
        Field("date", "اليوم", "date", default=True),
        Field("assignee", "المشرف", "pick", path="assignee__first_name", default=True),
        Field("branch", "الفرع", "pick", path="branch__name", default=True),
        Field("kind", "التقرير", "choice", choices=_kinds, default=True),
        Field("done", "اتعملت في يومها", "bool", default=True, words=("اتعملت في يومها", "ماتعملتش في يومها")),
        Field("note", "ملاحظة", "text"),
        Field("planned_by", "خططها", "pick", path="planned_by__first_name"),
    ],
    rows=_plan, may=lambda u: can(u, "plan.view"), date="date", branch="branch")
