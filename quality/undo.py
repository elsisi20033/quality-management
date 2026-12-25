"""«تراجع»: after something is deleted, the message that says so carries a button that brings it back, for a few seconds
(«الإعدادات › تسهيل الاستخدام»). While it is on, the pages delete at the first tap instead of asking «متأكد؟».

A view that deletes calls `deleted(request, text)` instead of `messages.success`. What can be brought back is noted in
the person's session, so only the one who deleted it can, whatever their permission on «المحذوفات». After those
seconds it stays in «المحذوفات» as before. Not used for users, jobs and report types (bringing them back gives
permissions back) nor for deleting for good: those still ask."""
import time

from django.contrib import messages
from django.db import transaction
from django.shortcuts import redirect
from django.views.decorators.http import require_POST

from . import audit, deleted as trash
from .general import current
from .models import Complaint, DeletedRecord, Evaluation

LATE = 30   # seconds more than the button shows: a slow connection doesn't lose the tap


def deleted(request, text, report=None, photo_of=None):
    """Say `text`, with «تراجع» when it can be undone. `report`: the report just moved to the trash (anything else is
    found by its copy in «المحذوفات»). `photo_of`: the report or complaint a photo or video was deleted from."""
    record = (audit.request_state() or {}).get("deleted", {}).get("record")
    if not current().easy_undo or not (report or record):
        messages.success(request, text)
        return
    request.session["undo"] = {
        "text": text, "at": int(time.time()), "shown": False,
        "report": report.pk if report else None, "record": None if report else record.pk,
        "photo_of": [type(photo_of).__name__, photo_of.pk] if photo_of else None}


def offer(request):
    """What the page's message shows, once: {"text", "seconds"}, or None."""
    note = request.session.get("undo")
    if not note or note["shown"]:
        return None
    request.session["undo"] = {**note, "shown": True, "at": int(time.time())}
    return {"text": note["text"], "seconds": current().undo_seconds}


@require_POST
def undo(request):
    """The button: bring it back, then the same page again."""
    from .tracking import _back
    note = request.session.pop("undo", None)
    if not note or time.time() - note["at"] > current().undo_seconds + LATE:
        messages.error(request, "وقت التراجع خلص. مدير النظام يقدر يرجّعها من «المحذوفات».")
        return redirect(_back(request))
    error = _bring_report(request, note["report"]) if note["report"] else _bring_record(request, note)
    if error:
        messages.error(request, error)
    else:
        messages.success(request, "اتراجعت عن المسح، وكل حاجة رجعت زي ما كانت.")
    return redirect(_back(request))


def _bring_report(request, pk):
    from .views.trash_pages import bring_back
    with transaction.atomic():
        report = Evaluation.all_objects.select_for_update(of=("self",)).select_related("branch").filter(
            pk=pk, deleted_at__isnull=False, deleted_by=request.user).first()
        return bring_back(report, request.user) if report else "التقرير ده رجع قبل كده أو اتمسح نهائي."


def _bring_record(request, note):
    record = DeletedRecord.objects.filter(pk=note["record"], user=request.user).first()
    if record is None:
        return "دي رجعت قبل كده أو اتمسحت نهائي."
    kind, pk = note["photo_of"] or ("", None)
    if kind == "Evaluation":
        return _bring_report_photo(request, record, pk)
    error = trash.restore(record, request.user)
    if kind == "Complaint" and not error:
        from .complaints.followup import log
        complaint = Complaint.objects.get(pk=pk)
        complaint.refresh_documented()   # «موثقة» follows the photos and videos
        log(complaint, request.user, "رجّع صورة أو فيديو اتمسح بالغلط")
    return error


def _bring_report_photo(request, record, pk):
    """The photo's return goes in the report's «سجل التعديلات», as its delete did."""
    from .views.entry_save import _record_change, _snapshot
    from .views.report_pages import _can_edit
    with transaction.atomic():
        report = Evaluation.objects.select_for_update(of=("self",)).select_related("branch").filter(pk=pk).first()
        if report is None or not _can_edit(request.user, report):   # approved meanwhile: closed for changes
            return "التقرير ده مبقاش ينفع يتعدّل، فالصورة هتفضل في «المحذوفات»."
        before = _snapshot(report)
        error = trash.restore(record, request.user)
        if not error:
            _record_change(report, request.user, False, before, "رجوع صورة اتمسحت بالغلط")
        return error
