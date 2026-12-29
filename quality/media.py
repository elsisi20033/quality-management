"""Uploaded photos (and the videos of complaints and the explainer videos): served only to logged-in users who may see the photo's branch.

Without a front proxy (dev, systemd service) Django streams the file itself. Behind nginx (Docker),
set DJANGO_MEDIA_ACCEL_PREFIX=/_protected_media/ and Django only checks permission, then hands the
file to nginx through an X-Accel-Redirect header (nginx serves that location as `internal`).
"""
import re
from urllib.parse import quote

from django.conf import settings
from django.http import FileResponse, Http404, HttpResponse, StreamingHttpResponse
from django.views.decorators.http import require_GET

from .images import small_copy
from .maint import may_see_line
from .models import ActionPhoto, Evaluation, LinePhoto, SupplierPhoto
from .permissions import can
from .workflow import scope_for, sees_critical


@require_GET
def photo_file(request, path):
    # exact match on the stored name: no path traversal, and thumbs/other files are never served
    if path.startswith("supplier/"):   # a supplier evaluation's photo
        return _supplier_photo(request, path)
    if path.startswith("complaints/videos/"):   # a customer complaint's video
        return _complaint_video(request, path)
    if path.startswith("complaints/"):   # a customer complaint's photo
        return _complaint_photo(request, path)
    if path.startswith("claims/"):   # a fault reported to maintenance
        return _claim_photo(request, path)
    if path.startswith("guides/"):   # an explainer video
        return _guide_video(request, path)
    photo = LinePhoto.objects.filter(image=path).select_related("line__evaluation").first()
    evaluation = photo.line.evaluation if photo else None
    if photo is None:   # a corrective action's after-fix photo
        photo = ActionPhoto.objects.filter(image=path).select_related("action__evaluation").first()
        evaluation = photo.action.evaluation if photo else None
    if photo is None:
        raise Http404
    if not scope_for(request.user, Evaluation.all_objects.filter(pk=evaluation.pk)).exists():
        # a critical item at 0 is shown to the operations manager before the report is approved
        # and a problem on maintenance to whoever sorts them (quality/maint/)
        if not (isinstance(photo, LinePhoto) and not evaluation.deleted_at
                and (sees_critical(request.user, photo.line) or may_see_line(request.user, photo.line))):
            raise Http404
    if evaluation.deleted_at and not can(request.user, "trash.view"):   # in the trash
        raise Http404
    return _send(photo, small="small" in request.GET)


def _supplier_photo(request, path):
    from .suppliers import scoped
    photo = SupplierPhoto.objects.filter(image=path).first()
    if photo is None or not can(request.user, "supplier.view") or not scoped(request.user).filter(
            pk=photo.report_id).exists():
        raise Http404
    return _send(photo)


def _complaint_photo(request, path):
    from .complaints import scoped
    from .models import ComplaintPhoto
    photo = ComplaintPhoto.objects.filter(image=path).first()
    if photo is None or not scoped(request.user).filter(pk=photo.complaint_id).exists():
        raise Http404
    return _send(photo)


def _claim_photo(request, path):
    from .claims import visible
    from .models import ClaimPhoto
    photo = ClaimPhoto.objects.filter(image=path).first()
    if photo is None or not visible(request.user).filter(pk=photo.claim_id).exists():
        raise Http404
    return _send(photo)


def _complaint_video(request, path):
    from .complaints import scoped
    from .complaints.videos import content_type
    from .models import ComplaintVideo
    video = ComplaintVideo.objects.filter(file=path).first()
    if video is None or not scoped(request.user).filter(pk=video.complaint_id).exists():
        raise Http404
    return _send_video(request, video.file, content_type(video.kind))


def _guide_video(request, path):
    from .guides import may_watch
    from .models import GuideVideo
    video = GuideVideo.objects.filter(file=path).first()
    if video is None or not may_watch(request.user, video):
        raise Http404
    return _send_video(request, video.file, "video/mp4")


def _send_video(request, stored, kind):
    prefix = getattr(settings, "MEDIA_ACCEL_PREFIX", "")
    if prefix:   # nginx sends it (and answers the player's «Range» requests itself)
        response = HttpResponse(content_type=kind)
        response["X-Accel-Redirect"] = prefix.rstrip("/") + "/" + quote(stored.name)
        return response
    return _ranged(request, stored, kind)


RANGE_RE = re.compile(r"bytes=(\d*)-(\d*)$")


def _ranged(request, stored, kind):
    """Without nginx: the video, or the part of it the player asks for («Range»; the iPhone won't play without it)."""
    try:
        f = stored.open("rb")
    except FileNotFoundError:
        raise Http404 from None
    size = stored.size
    m = RANGE_RE.match(request.headers.get("Range", "").strip())
    if not m or not (m.group(1) or m.group(2)):
        response = FileResponse(f, content_type=kind)
    else:
        if m.group(1):
            start, end = int(m.group(1)), int(m.group(2) or size - 1)
        else:   # «bytes=-500» = the last 500 bytes
            start, end = max(size - int(m.group(2)), 0), size - 1
        end = min(end, size - 1)
        if start > end:
            f.close()
            response = HttpResponse(status=416)
            response["Content-Range"] = f"bytes */{size}"
            return response
        f.seek(start)
        response = StreamingHttpResponse(_chunks(f, end - start + 1), status=206, content_type=kind)
        response["Content-Range"] = f"bytes {start}-{end}/{size}"
        response["Content-Length"] = str(end - start + 1)
    response["Accept-Ranges"] = "bytes"
    response["Cache-Control"] = "private, max-age=86400"
    return response


def _chunks(f, left, size=64 * 1024):
    with f:
        while left > 0:
            data = f.read(min(size, left))
            if not data:
                break
            left -= len(data)
            yield data


SMALL = 240   # the longest side of a small copy: sharp in a box of 80 on a phone


def _send(photo, small=False):
    """The photo, or (`?small=1`) its small copy: for a page that shows many of them on a weak connection."""
    name = photo.image.name
    if small:
        try:
            name = small_copy(photo, SMALL).relative_to(settings.MEDIA_ROOT).as_posix()
        except OSError:   # it can't be made: the photo itself
            pass
    prefix = getattr(settings, "MEDIA_ACCEL_PREFIX", "")
    if prefix:
        # no Cache-Control here: nginx keeps it on its own answer even when it then fails to read the file, and
        # browsers kept that 403 / 404 for a day. nginx adds it on a photo it did send (deploy/nginx/default.conf).
        response = HttpResponse(content_type="image/jpeg")
        response["X-Accel-Redirect"] = prefix.rstrip("/") + "/" + quote(name)
        return response
    try:
        response = FileResponse(photo.image.storage.open(name, "rb"), content_type="image/jpeg")
    except FileNotFoundError:
        raise Http404 from None
    response["Cache-Control"] = "private, max-age=86400"
    return response
