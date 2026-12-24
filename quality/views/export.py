"""The PDF and Excel reports of the reports list: making the file (`make_pdf`, `make_xlsx`, also used by the
background reports in quality/exports/) and the two links that make it while the person waits."""
from urllib.parse import quote

from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.utils import timezone

from .. import pdf as pdf_file
from ..brand import brand_logo
from ..exports.direct import made_now
from ..exports.runner import Refused
from ..general import current as general
from ..images import report_thumb
from ..models import Evaluation, report_of, rtype
from ..permissions import allowed_branches, can, hide_unapproved
from .entry_form import _parse_date

# the filters of the reports list that the report uses (kept with a background report)
PARAMS = ("report", "branch", "from", "to")


def may_export(user, params):
    """Whether `user` may make this report (the export permission and seeing this kind of report)."""
    return can(user, "export.view") and can(user, f"report.{report_of(params.get('report'))}.view")


def _asked(user, params):
    """(from, to, branches the user may see, their evaluations not read yet) for the list page's filters `params`; the
    period is this month so far when left out."""
    if not may_export(user, params):
        raise PermissionDenied
    today = timezone.localdate()
    date_from = _parse_date(params.get("from")) or today.replace(day=1)
    date_to = _parse_date(params.get("to")) or today
    if date_from > date_to:
        date_from, date_to = date_to, date_from
    branches = allowed_branches(user)
    if str(params.get("branch") or "").isdigit():
        branches = branches.filter(pk=params["branch"])
    branches = list(branches)
    rows = hide_unapproved(user, Evaluation.objects.filter(
        branch__in=branches, kind=report_of(params.get("report")), date__gte=date_from, date__lte=date_to))
    return date_from, date_to, branches, rows


def report_input(user, params):
    """`_asked` with the evaluations read, or Refused when they are more than one file may hold."""
    date_from, date_to, branches, rows = _asked(user, params)
    most = general().export_reports
    if rows.count() > most:
        raise Refused(f"التقارير في الفترة دي أكتر من {most}. قصّر الفترة أو اختار فرع.")
    return date_from, date_to, branches, list(
        rows.select_related("branch", "created_by").prefetch_related("lines__item", "lines__photos").order_by("date"))


def _report_input(request):
    return report_input(request.user, request.GET)


def _report_title(kind, quality_title):
    if kind == "quality":
        return quality_title
    return "تقرير الصيانة الأسبوعي" if kind == "maintenance" else f"تقرير {rtype(kind).name}"


def describe(user, params):
    """A short name of the report, as «تقرير الجودة — فرع س — 2026-12-01 لـ 2026-12-19» (for the list of
    reports made in the background)."""
    date_from, date_to, branches, _ = _asked(user, params)
    kind = report_of(params.get("report"))
    who = branches[0].name if len(branches) == 1 else "كل الفروع"
    # the dates inside LRI / PDI, so they read left to right inside the Arabic text
    return f"{_report_title(kind, 'تقرير الجودة')} — {who} — \u2066{date_from:%Y-%m-%d}\u2069 لـ \u2066{date_to:%Y-%m-%d}\u2069"


def make_xlsx(user, params):
    """(the Excel file's bytes, its file name) of the report for these filters."""
    from .. import report
    from ..excel import workbook

    date_from, date_to, branches, evaluations = report_input(user, params)
    kind = report_of(params.get("report"))
    maint = kind == "maintenance"
    content = workbook(report.build(evaluations, branches), date_from, date_to, title=_report_title(kind, "تقرير الزيارات"))
    who = branches[0].name if len(branches) == 1 else "كل-الفروع"
    name = f"تقرير-{'الصيانة' if maint else 'الجودة' if kind == 'quality' else rtype(kind).name}-{who}-{date_from:%Y-%m-%d}-{date_to:%Y-%m-%d}.xlsx".replace(" ", "-")
    return content, name


def make_pdf(user, params, base_url):
    """(the PDF's bytes, its file name) of visits in a period: scores, problems, improved / recurring."""
    from django.template.loader import render_to_string
    from .. import report

    date_from, date_to, branches, evaluations = report_input(user, params)
    data = report.build(evaluations, branches)
    for r in data["reports"]:
        for p in r["photo_problems"]:
            for ph in p["photos"]:
                try:
                    ph["src"] = report_thumb(ph["photo"])
                except (OSError, ValueError):
                    ph["src"] = None  # file missing on disk: skip it in the PDF
            p["photos"] = [ph for ph in p["photos"] if ph["src"]]
        r["photo_problems"] = [p for p in r["photo_problems"] if p["photos"]]
    single = data["reports"][0]["branch"] if len(data["reports"]) == 1 else None
    kind = report_of(params.get("report"))
    html = render_to_string("quality/report_pdf.html", {
        **data, "date_from": date_from, "date_to": date_to, "single": single,
        "scope": single.name if single else (branches[0].name if len(branches) == 1 else "كل الفروع"),
        "generated_by": user.first_name or user.username,
        "generated_at": timezone.localtime(), "status": report.STATUS,
        "report_title": _report_title(kind, "تقرير زيارات الجودة"), **brand_logo(),
    })
    pdf = pdf_file.make(html, base_url)
    return pdf, f"{kind}-report-{date_from:%Y%m%d}-{date_to:%Y%m%d}.pdf"


def xlsx_response(content, name):
    resp = HttpResponse(content, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = f"attachment; filename=\"quality-report.xlsx\"; filename*=UTF-8''{quote(name)}"
    return resp


def pdf_response(content, name):
    resp = HttpResponse(content, content_type="application/pdf")
    resp["Content-Disposition"] = f'inline; filename="{name}"'
    return resp


def report_xlsx(request):
    """Same report as the PDF, as an Excel workbook, made while the person waits (open to every user with the
    export permission, scoped to their branches)."""
    return made_now(request, lambda: xlsx_response(*make_xlsx(request.user, request.GET)))


def report_pdf(request):
    """The PDF report, made while the person waits."""
    return made_now(request, lambda: pdf_response(
        *make_pdf(request.user, request.GET, request.build_absolute_uri("/"))))
