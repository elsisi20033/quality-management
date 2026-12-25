"""«صانع التقارير»: the page (choose the data, columns, period, filters, grouping and see the result), the Excel
file, and saving / deleting a report."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .. import undo
from ..general import current as general
from ..models import SavedReport
from ..permissions import allowed_branches, can, require, role_choices
from . import saved as saved_reports
from . import export
from .fields import KIND_OPS, OPS, PERIODS
from .run import COUNT, run
from .sources import available
from .spec import Spec, measure_options

PICK_LIMIT = 300   # values offered in a «pick» filter


def _chosen(request):
    """(the kind of data chosen, its fields for this person, the report's choices); None when nothing is chosen."""
    src = next((s for s in available(request.user) if s.key == request.GET.get("data")), None)
    if src is None:
        return None
    fields = src.fields(request.user)
    return src, fields, Spec.read(src, fields, request.GET)


def _picks(user, spec, field):
    """The values a «pick» field has in the chosen period (for its filter's list)."""
    src = spec.source
    date_path = spec.fields[src.date].path
    qs = src.rows(user).filter(**{f"{date_path}__gte": spec.start, f"{date_path}__lte": spec.end})
    values = qs.order_by(field.path).values_list(field.path, flat=True).distinct()[:PICK_LIMIT]
    return [(v, v) for v in values if v not in (None, "")]


def _field_info(user, spec):
    """What the filter rows need to know of each field (for builder.js): its kind, comparisons and choices."""
    out = {}
    for key, f in spec.fields.items():
        if not f.filterable:
            continue
        choices = (f.options(user) if f.kind == "choice" else f.yes_no if f.kind == "bool"
                   else _picks(user, spec, f) if f.kind == "pick" else [])
        out[key] = {"label": f.label, "kind": f.kind, "ops": [[op, OPS[op]] for op in KIND_OPS[f.kind]],
                    "choices": [[str(v), str(label)] for v, label in choices]}
    return out


@require("builder.view")
def builder(request):
    user = request.user
    ctx = {"sources": available(user), "saved": saved_reports.visible(user), "can_save": can(user, "builder.edit")}
    current = saved_reports.find(user, request.GET.get("saved", ""))
    ctx["current"] = current
    chosen = _chosen(request)
    if chosen:
        src, fields, spec = chosen
        result = run(user, spec)
        screen = general().builder_screen
        ctx.update({
            "src": src, "spec": spec, "fields": fields, "result": result, "shown": [list(zip(result.headers, row)) for row in result.rows[:screen]],
            "total": list(zip(result.headers, result.total)) if result.total else None,
            "more": max(0, len(result.rows) - screen), "periods": PERIODS, "count_key": COUNT,
            "measures": measure_options(fields), "query": spec.query(), "ran": bool(request.GET.get("run")),
            "branches": allowed_branches(user).order_by("order", "name") if src.branch else [],
            "filter_rows": [*spec.filters, ("", "", "")],
            "field_info": _field_info(user, spec),
            "groupable": [f for f in fields.values() if f.kind != "text" or f.compute],
            "roles": role_choices(),
        })
    return render(request, "quality/builder/page.html", ctx)


def _file(request, fmt):
    """The report's file made while the person waits (when «في الخلفية» is off, or the page's script didn't run)."""
    from ..exports import made_now
    from ..views.export import pdf_response, xlsx_response
    if not export.may(request.user, request.GET):
        raise PermissionDenied
    answer = pdf_response if fmt == "pdf" else xlsx_response
    return made_now(request, lambda: answer(
        *export.make(request.user, fmt, request.GET, request.build_absolute_uri("/"))))


@require("builder.view")
def builder_xlsx(request):
    return _file(request, "xlsx")


@require("builder.view")
def builder_pdf(request):
    return _file(request, "pdf")


@require_POST
@require("builder.edit")
def builder_save(request):
    """Save the report on the page under a name (a new one, or the person's own one being changed)."""
    user = request.user
    source, query = saved_reports.clean_query(user, request.POST.get("query", ""))
    name = request.POST.get("name", "").strip()[:120]
    if not source or not name:
        messages.error(request, "اكتب اسم للتقرير.")
        return redirect(reverse("builder") + ("?" + query if query else ""))
    report = None
    if request.POST.get("id", "").isdigit():
        report = SavedReport.objects.filter(pk=request.POST["id"], owner=user).first()
    report = report or SavedReport(owner=user)
    codes = {code for code, _ in role_choices()}
    report.name, report.source, report.query = name, source, query
    report.roles = [r for r in request.POST.getlist("roles") if r in codes]
    report.everyone = request.POST.get("everyone") == "1"
    report.save()
    messages.success(request, f"اتحفظ التقرير «{name}».")
    return redirect(reverse("builder") + f"?{query}&saved={report.pk}")


@require_POST
@require("builder.view")
def builder_delete(request, pk):
    """Delete one's own saved report (kept in «المحذوفات»)."""
    report = get_object_or_404(SavedReport, pk=pk, owner=request.user)
    report.delete()
    undo.deleted(request, f"اتمسح التقرير «{report.name}».")
    return redirect("builder")
