"""The complaints list: its filters, how many there are and how many wait for an action, and the Excel export.
The charts and the compensation are on the complaints dashboard only (dashboard_page.py)."""
from django.core.exceptions import PermissionDenied
from django.db.models import Exists, OuterRef, Q
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone

from ..models import Branch, ComplaintDeptAction, ComplaintType, Department
from ..permissions import allowed_branches, can, require
from .common import _date, scoped
from . import phone as phones
from . import filters
from .hours import list_filter
from .tabs import tabs_context

# the stages counted above the list: an action somebody still owes
WAITING_ACTION = ("capa", "dept")

# ── list ───────────────────────────────────────────────────────────────────────────────────────────────────────

STAGES = [("safety", "مستنية مشرف الجودة"), ("capa", "مستنية إجراء الفرع"), ("feedback", "مستنية الفيد باك"),
          ("dept", "مستنية إجراء الإدارة"), ("root", "مستنية السبب الجذري"),
          ("done", "خلصت")]


def _stage_q(stage):
    """The complaints in `stage`; 'open' = every one not done yet. «dept» and «root» also hold the ones that wait for
    something else at the same time: a department works on its action while the customer is called."""
    if stage == "open":
        return ~_stage_q("done")
    dept_open = Q(dept_action_required=True) & Q(Exists(ComplaintDeptAction.objects.filter(complaint=OuterRef("pk"), action="")))
    if stage == "dept":
        return dept_open
    root_open = Q(root_required=True, root_cause="", root_note="") & ~Q(verified="no")   # Complaint.waiting_root
    if stage == "root":
        return root_open
    # the same order as Complaint.stage: the quality supervisor first, then the branch's corrective action …
    safety_open = Q(safety=True, safety_open__isnull=True)
    if stage == "safety":
        return safety_open
    capa_open = ~safety_open & Q(capa_required=True, capa_action="")
    if stage == "capa":
        return capa_open
    waiting = safety_open | capa_open
    if stage == "feedback":
        return ~waiting & Q(feedback="")
    if stage == "done":
        return ~waiting & ~Q(feedback="") & ~dept_open & ~root_open
    return Q()


def _filtered(request):
    today = timezone.localdate()
    start = _date(request.GET.get("from")) or today.replace(day=1)
    end = _date(request.GET.get("to")) or today
    f = {k: request.GET.get(k, "").strip() for k in ("branch", "type", "stage", "dept", "q", "same")}
    qs = scoped(request.user).filter(date__gte=start, date__lte=end)
    period = filters.Period(qs, request.user)
    f.update(filters.read(request.GET))
    qs = filters.narrow(qs, f, period)
    if f["branch"].isdigit():
        qs = qs.filter(branch_id=f["branch"])
    if f["type"]:
        qs = qs.filter(type=f["type"])
    if f["dept"]:
        qs = qs.filter(department=f["dept"])
    if f["stage"] in dict(STAGES) or f["stage"] == "open":
        qs = qs.filter(_stage_q(f["stage"]))
    if f["same"]:   # «customers who complained more than once»: all of this customer's complaints
        qs = phones.same_customer(qs, f["same"])
    if f["q"]:
        q = Q(customer__icontains=f["q"]) | Q(details__icontains=f["q"]) | Q(order_no=f["q"])
        by_phone = phones.search_q(f["q"], phones.sees_phone(request.user))
        if by_phone is not None:
            q |= by_phone
        if f["q"].isdigit():
            q |= Q(pk=int(f["q"]))
        qs = qs.filter(q)
    # from the dashboard's «تحليل الوقت والتاريخ»: hours, a day of the week
    q, f["time_words"], f["time_keep"] = list_filter(request.GET)
    f["main"], f["more"] = filters.fields(f, period)
    f["chips"] = filters.chips(f, f["main"], f["more"], request.GET)
    # the filters under «فلاتر أكتر» start open when one of them is on
    f["more_on"] = any(x["chosen"] for _, found in f["more"] for x in found if not x.get("times"))
    if f["same"]:
        f["chips"].append({"text": "كل شكاوى عميل واحد", "url": filters.without(request.GET, "same")})
    if f["time_words"]:
        f["chips"].append({"text": " · ".join(f["time_words"]), "url": filters.without(request.GET, *f["time_keep"])})
    return qs.filter(q), start, end, f


@require("complaint.view", "complaint.edit")
def complaint_list(request):
    qs, start, end, f = _filtered(request)
    if request.GET.get("export") == "xlsx":
        if not can(request.user, "export.view"):   # hiding the button isn't enough: the address can be typed
            raise PermissionDenied
        return _export(qs.order_by("date", "id"), start, end, who=can(request.user, "complaint_who.view"),
                       show_phone=phones.sees_phone(request.user))
    total = qs.count()
    show_phone = phones.sees_phone(request.user)
    rows = list(qs[:300])
    return render(request, "quality/complaints/list.html", {
        **tabs_context(request.user, "list"),
        "rows": rows, "more": max(total - 300, 0), "total": total,
        "start": start, "end": end, "f": f,
        "branches": allowed_branches(request.user, Branch.objects.filter(type="sales")),
        "types": ComplaintType.objects.all(), "depts": Department.objects.filter(takes_complaints=True),
        "stages": STAGES, "show_phone": show_phone,
        "waiting": [(k, label, qs.filter(_stage_q(k)).count()) for k, label in STAGES if k in WAITING_ACTION],
        "query": filters.without(request.GET),
    })


def _export(qs, start, end, who=False, show_phone=False):
    """The Excel file. The «سجلها» column (who recorded it) only for whoever has «complaint_who.view»; the customer's
    number as stars for whoever lacks «complaint_phone.view»."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    from ..excel import add_row

    wb = Workbook()
    ws = wb.active
    ws.title = "الشكاوى"
    ws.sheet_view.rightToLeft = True
    head = ["رقم", "التاريخ", "الفرع", "اسم العميل", "رقم العميل", "طريقة الطلب", "رقم الأوردر", "وقت تنفيذ الطلب",
            "وقت تلقي الشكوى", "نوع المشكلة", "المسؤول", "السبب الأولي", "المندوب", "التفاصيل", "الإجراء المتخذ",
            "رد العميل", "تم التعويض", "نوع التعويض", "تكلفة التعويض", "شكوى موثقة", "ملاحظات", "الإدارة المسؤولة",
            "الحالة النهائية", "تقييم التشغيل", "الفيد باك", "إجراء الفرع", "المرحلة", "سجلها",
            "اتأكدت؟", "تنبيه", "التعويض يتحمّل على", "سبب التحميل", "مين طلب", "متابعة سلامة الغذاء",
            "المشكلة قائمة؟", "السبب الجذري", "شرح السبب الجذري", "المسؤولية على", "إجراء الإدارات", "المتابعات"]
    recorder = head.index("سجلها")
    if not who:
        del head[recorder]
    ws.append(head)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="D72445")
    for c in qs.select_related("branch", "created_by").prefetch_related("dept_replies__department"):
        row = ([c.pk, c.date, c.branch.name, c.customer, phones.shown(c.phone, show_phone), c.channel, c.order_no,
                   c.order_time.strftime("%H:%M") if c.order_time else "",
                   c.complaint_time.strftime("%H:%M") if c.complaint_time else "", c.type, c.responsibles_text, c.causes_text,
                   c.driver, c.details, c.action, c.reply, "نعم" if c.compensated else "لا", c.comp_type,
                   float(c.comp_cost), "نعم" if c.documented else "لا", c.notes, c.department, c.final_status,
                   c.ops_rating, c.feedback, c.capa_action, c.stage[1],
                   (c.created_by.get_full_name() or c.created_by.username) if c.created_by else "",
                   c.get_verified_display(), "نعم" if c.warning else "", c.charge_label, c.charge_reason, c.charge_asked_by, c.safety_action,
                   "" if c.safety_open is None else ("قائمة" if c.safety_open else "مش قائمة"),
                   c.root_cause, c.root_note, "، ".join(a.department.name for a in c.dept_actions.all()),
                   "\n".join(f"{a.department.name}: {a.action}" for a in c.dept_actions.all() if a.action),
                   "\n".join(f"{r.author}: {' — '.join(x for x in (r.call_result, r.text) if x)}" for r in c.dept_replies.all())])
        if not who:
            del row[recorder]
        add_row(ws, row)
    for row in ws.iter_rows(min_row=2):
        row[1].number_format = "dd/mm/yyyy"
        row[13].alignment = Alignment(wrap_text=True, vertical="top")
    widths = {"A": 7, "B": 12, "C": 12, "D": 18, "E": 14, "N": 50}
    for col, w in widths.items():
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A2"
    import io
    buf = io.BytesIO()
    wb.save(buf)
    resp = HttpResponse(buf.getvalue(),
                        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = f'attachment; filename="complaints-{start}-{end}.xlsx"'
    return resp
