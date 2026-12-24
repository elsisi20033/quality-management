"""Videos of a complaint: checking an uploaded video before it is saved, and deleting one uploaded by mistake (the 🗑
on the complaint's page).

How many, how big and which kinds are allowed is set in «الإعدادات › الإعدادات العامة › الصور والفيديو»
(GeneralSettings.videos_complaint / video_mb / video_kinds). A video is kept as it was recorded: the server has no
tool to shrink videos, so it only checks the size and that the file really is a video of an allowed kind."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect

from ..general import current as general
from ..models import ComplaintVideo
from ..permissions import require
from .common import may_change, scoped
from .followup import log

# every kind the app understands: extension → (its name on the settings page, content type, how the file starts).
# Which of them may be uploaded is chosen in the settings.
KINDS = {
    "mp4": ("MP4", "video/mp4", "ftyp"),
    "mov": ("MOV (آيفون)", "video/quicktime", "ftyp"),
    "3gp": ("3GP", "video/3gpp", "ftyp"),
    "m4v": ("M4V", "video/x-m4v", "ftyp"),
    "webm": ("WEBM", "video/webm", "ebml"),
    "mkv": ("MKV", "video/x-matroska", "ebml"),
    "avi": ("AVI", "video/x-msvideo", "riff"),
}
KIND_CHOICES = [(k, v[0]) for k, v in KINDS.items()]


class InvalidVideo(Exception):
    """Why an uploaded file can't be saved as a video (said to the user)."""


def content_type(kind):
    return KINDS.get(kind, ("", "application/octet-stream"))[1]


def _looks_like(head, family):
    """True when the first bytes of the file match its family (a renamed photo or page is refused)."""
    if family == "ftyp":    # MP4 / MOV / 3GP: «ftyp» after the first 4 bytes
        return head[4:8] == b"ftyp"
    if family == "ebml":    # WEBM / MKV
        return head[:4] == b"\x1a\x45\xdf\xa3"
    if family == "riff":    # AVI
        return head[:4] == b"RIFF" and head[8:12] == b"AVI "
    return False


def check(upload):
    """The kind of an uploaded video (its extension), or InvalidVideo with the reason."""
    s = general()
    allowed = [k for k in (s.video_kinds or []) if k in KINDS]
    kind = upload.name.rsplit(".", 1)[-1].lower() if "." in upload.name else ""
    if kind not in allowed:
        names = "، ".join(KINDS[k][0] for k in allowed) or "مفيش"
        raise InvalidVideo(f"نوع الفيديو مش مسموح. المسموح: {names}.")
    if upload.size > s.video_mb * 1024 * 1024:
        raise InvalidVideo(f"الفيديو أكبر من {s.video_mb} ميجا.")
    upload.seek(0)
    head = upload.read(12)
    upload.seek(0)
    if not _looks_like(head, KINDS[kind][2]):
        raise InvalidVideo("الملف ده مش فيديو.")
    return kind


@require("complaint.edit")
def complaint_video_delete(request, pk):
    """POST: delete one video of a complaint, then back to the complaint."""
    video = get_object_or_404(ComplaintVideo, pk=pk)
    c = get_object_or_404(scoped(request.user), pk=video.complaint_id)
    if not may_change(request.user, c):
        raise PermissionDenied
    if request.method == "POST":
        video.delete()   # the file goes with it (post_delete)
        c.refresh_documented()
        log(c, request.user, f"مسح فيديو من الشكوى (فاضل {c.videos.count()})")
        messages.success(request, "اتمسح الفيديو.")
    return redirect("complaint_detail", pk=c.pk)
