"""The PDF of the maintenance problems, to send to the maintenance company: by branch, each problem with the day it was
found and its photos. Made in the background like the app's other reports (quality/exports/: «maint» source), or while
the person waits. It says nothing of who is late or who the score counts on: that stays inside the company."""
from django.template.loader import render_to_string
from django.utils import timezone

from .. import pdf as pdf_file
from ..brand import brand_logo
from ..exports import Refused, Source, made_now, register
from ..images import report_thumb
from ..models import Branch, ClaimSettings, MaintenanceType
from ..permissions import can, require
from .filters import KEYS, UNSORTED, Filters
from .found import problems, types_for
from .page import by_branch


def _clean(params):
    return {k: str(params.get(k) or "") for k in KEYS}


def _may(user, params):
    return can(user, "maint.view") and can(user, "export.view")


def _title(filters):
    if filters.type == UNSORTED:
        return "تقرير الصيانة: لسه متوجهتش"
    kind = MaintenanceType.objects.filter(pk=filters.type).first() if filters.type.isdecimal() else None
    return f"تقرير {kind.name}" if kind else "تقرير الصيانة"


def _scope(filters):
    """The branch the report is about, in words."""
    branch = Branch.objects.filter(pk=filters.branch).first() if filters.branch.isdecimal() else None
    return branch.name if branch else "كل الفروع"


def _describe(user, params):
    filters = Filters(params)
    return f"{_title(filters)} — {_scope(filters)}"


def _photos(problem, most):
    """The addresses of the small copies of its photos; one missing from the disk is left out."""
    out = []
    for photo in problem.photos[:most]:
        try:
            out.append(report_thumb(photo))
        except (OSError, ValueError):
            pass
    return out


def _by_branch(found, most_photos):
    """[(branch, its problems)], numbered through the whole report so that one can be named by its number."""
    groups = {}
    for number, p in enumerate(found, 1):
        p.number, p.pictures = number, _photos(p, most_photos)
        groups.setdefault(p.branch, []).append(p)
    return list(groups.items())


def make_pdf(user, params, base_url):
    """(the PDF's bytes, its file name)."""
    settings, filters = ClaimSettings.get(), Filters(params)
    found = filters.of_type(filters.in_scope(problems(user)))
    if len(found) > settings.report_most:
        raise Refused(f"المشاكل أكتر من {settings.report_most}. اختار فرع أو فترة أقصر.")
    types = types_for(found) if not filters.type else []
    html = render_to_string("quality/maint/pdf.html", {
        "report_title": _title(filters), "scope": _scope(filters), "f": filters, "note": settings.report_note,
        "total": len(found), "types": types, "table": by_branch(found, types),
        "groups": _by_branch(found, settings.report_photos), "generated_by": user.first_name or user.username,
        "generated_at": timezone.localtime(), **brand_logo()})
    return pdf_file.make(html, base_url), f"maintenance-{timezone.localdate():%Y%m%d}.pdf"


def _make(user, fmt, params, base_url):
    return make_pdf(user, params, base_url)


register(Source("maint", _may, _describe, _make, clean=_clean, formats=("pdf",)))


@require("maint.view")
@require("export.view")
def maint_pdf(request):
    """The PDF, made while the person waits."""
    from ..views.export import pdf_response   # here: the views import the parts of the app
    return made_now(request, lambda: pdf_response(
        *make_pdf(request.user, request.GET, request.build_absolute_uri("/"))))
