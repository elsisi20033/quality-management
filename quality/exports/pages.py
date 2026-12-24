"""The pages of the background reports: asking for one (the PDF / Excel buttons of the reports list), the list of
«تقاريري» with where each one is, a request's status for the page that waits, and opening the ready file."""
from urllib.parse import quote

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from ..general import current as general
from ..models import ReportExport
from .registry import SOURCES
from .runner import Refused, kick, start, still_sees

CONTENT_TYPES = {"pdf": "application/pdf",
                 "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


def _status(job):
    """What the waiting page needs to know about a request."""
    return {"id": job.pk, "status": job.status, "label": job.get_status_display(), "title": job.title,
            "fmt": job.get_fmt_display(), "error": job.error,
            "file": reverse("export_file", args=[job.pk]) if job.status == "done" else "",
            "check": reverse("export_status", args=[job.pk]), "page": reverse("exports")}


@require_POST
def export_start(request):
    """Ask for a report (POST: source, fmt and the source's filters). Answers JSON to the page's script, or goes
    to «تقاريري» for a plain form."""
    key, fmt = request.POST.get("source") or "list", request.POST.get("fmt")
    if key not in SOURCES or fmt not in SOURCES[key].formats:
        raise Http404
    by_script = request.headers.get("x-requested-with") == "fetch"
    try:
        job = start(request.user, key, fmt, request.POST, base_url=request.build_absolute_uri("/"))
    except Refused as e:
        if by_script:
            return JsonResponse({"error": str(e)}, status=429)
        messages.error(request, str(e))
        return redirect("exports")
    if by_script:
        return JsonResponse(_status(job))
    messages.info(request, "بنجهّز التقرير، وأول ما يجهز هيوصلك تنبيه.")
    return redirect("exports")


def exports(request):
    """«تقاريري»: the reports this person asked for, newest first (the page refreshes while one isn't ready)."""
    jobs = list(request.user.report_exports.all()[:50])
    if any(j.status == "waiting" for j in jobs):
        kick()   # after a restart nobody may be working on them
    return render(request, "quality/exports.html", {
        "jobs": jobs, "busy": any(not j.finished for j in jobs), "keep_days": general().export_keep_days})


@require_GET
def export_status(request, pk):
    job = get_object_or_404(ReportExport, pk=pk, user=request.user)
    if job.status == "waiting":
        kick()
    return JsonResponse(_status(job))


@require_GET
def export_file(request, pk):
    """The ready file (only for the person who asked for it). Gone after «التقرير الجاهز يفضل موجود» days."""
    job = get_object_or_404(ReportExport, pk=pk, user=request.user)
    if job.status != "done" or not job.file:
        messages.error(request, "التقرير ده لسه مجهزش أو اتمسح، اطلبه تاني.")
        return redirect("exports")
    if not SOURCES[job.source].may(request.user, job.params):
        raise PermissionDenied   # lost the permission since asking
    if job.scope and not still_sees(job):
        messages.error(request, "صلاحياتك أو فروعك اتغيرت من ساعة ما طلبت التقرير ده، اطلبه تاني.")
        return redirect("exports")
    try:
        f = job.file.open("rb")
    except (FileNotFoundError, ValueError):
        raise Http404
    resp = FileResponse(f, content_type=CONTENT_TYPES[job.fmt])
    how = "inline" if job.fmt == "pdf" else "attachment"
    resp["Content-Disposition"] = f"{how}; filename=\"report.{job.fmt}\"; filename*=UTF-8''{quote(job.filename)}"
    return resp
