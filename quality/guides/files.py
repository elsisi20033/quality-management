"""Checking an uploaded video and putting it in its place. Only MP4: it plays on every phone and computer."""
from django.db import transaction
from django.utils import timezone

from ..models import GuideSettings
from ..models.evaluations import erase_file
from . import mp4


class InvalidGuide(Exception):
    """Why an uploaded file can't be used (said to the person)."""


def check(upload):
    """The video's length in seconds, or InvalidGuide with the reason."""
    most = GuideSettings.get().max_mb
    if upload.size > most * 1024 * 1024:
        raise InvalidGuide(f"الفيديو أكبر من {most} ميجا. صغّره، أو كبّر الحد من إعدادات فيديوهات الشرح.")
    length = mp4.seconds(upload, upload.size)
    upload.seek(0)
    if not length:
        raise InvalidGuide("الملف ده مش فيديو MP4 سليم. احفظ الفيديو بنوع MP4 وارفعه تاني.")
    return length


@transaction.atomic
def put_file(video, upload):
    """Gives `video` (a GuideVideo, new or saved) this file, and saves it. The file it had is removed."""
    length = check(upload)
    old = type(video).objects.filter(pk=video.pk).first() if video.pk else None
    video.file, video.size_bytes, video.seconds, video.uploaded_at = upload, upload.size, length, timezone.now()
    video.save()
    if old and old.file:
        erase_file(old.file)
