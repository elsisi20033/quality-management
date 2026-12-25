"""Deleting a photo uploaded by mistake on a quality / maintenance report, from the report's page (the 🗑 on the
photo). Whoever may edit the report may delete its photos; the change goes in the report's «سجل التعديلات»."""
from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse

from .. import undo, workflow
from ..models import Evaluation, LinePhoto
from .entry_form import _lock_state, _need_photo
from .entry_save import _record_change, _snapshot
from .report_pages import _can_edit


def line_photo_delete(request, pk):
    """POST: delete one photo of a report's item, then back to the report at that item."""
    photo = get_object_or_404(LinePhoto.objects.select_related("line"), pk=pk)
    e = get_object_or_404(workflow.scope_for(request.user, Evaluation.objects.select_related("branch")),
                          pk=photo.line.evaluation_id)
    back = redirect(reverse("detail", args=[e.pk]) + f"#line-{photo.line_id}")
    if request.method != "POST":
        return back
    with transaction.atomic():
        # locked and read again: it may be approved, or its other photo deleted, at this very moment
        e = Evaluation.objects.select_related("branch").select_for_update(of=("self",)).get(pk=e.pk)
        return _delete(request, photo, e, back)


def _delete(request, photo, e, back):
    """The checks and the delete, on the locked report `e`."""
    if not _can_edit(request.user, e):
        messages.error(request, "مش مسموحلك تعدّل التقرير ده، فمش هينفع تمسح صوره.")
        return back
    line = photo.line
    # a problem item must keep a photo when the settings ask for one: the right photo goes in first
    if line.problem and _need_photo(e.kind) and line.photos.count() <= 1:
        messages.error(request, "دي الصورة الوحيدة للخطأ والصورة إجبارية: ضيف الصورة الصح من «تعديل» "
                                "وعلّم دي «حذف» في نفس الحفظ.")
        return back
    before = _snapshot(e)
    photo.delete()   # the file goes with it (post_delete)
    reason = "مسح صورة اترفعت بالغلط" if _lock_state(request.user, e) == "reason" else ""
    _record_change(e, request.user, False, before, reason)
    undo.deleted(request, f"اتمسحت الصورة من «{line.item_name[:60]}».", photo_of=e)
    return back
