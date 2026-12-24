"""Deleting a complaint's photo uploaded by mistake, from the complaint's page (the 🗑 on the photo). Whoever may
edit complaints may do it; it goes in the complaint's log."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect

from ..models import ComplaintPhoto
from ..permissions import require
from .common import may_change, scoped
from .followup import log


@require("complaint.edit")
def complaint_photo_delete(request, pk):
    """POST: delete one photo of a complaint, then back to the complaint."""
    photo = get_object_or_404(ComplaintPhoto, pk=pk)
    c = get_object_or_404(scoped(request.user), pk=photo.complaint_id)
    if not may_change(request.user, c):
        raise PermissionDenied
    if request.method == "POST":
        photo.delete()   # the file goes with it (post_delete)
        left = c.photos.count()
        c.refresh_documented()   # «موثقة» follows the photos and videos
        log(c, request.user, f"مسح صورة من الشكوى (فاضل {left})")
        messages.success(request, "اتمسحت الصورة.")
    return redirect("complaint_detail", pk=c.pk)
