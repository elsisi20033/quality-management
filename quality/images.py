"""Server-side photo shrinking: every uploaded image is re-encoded before it is stored."""
import io
import uuid

from django.core.files.base import ContentFile
from PIL import Image, ImageOps, UnidentifiedImageError

try:  # HEIC/HEIF photos from phones (Chrome can't decode them, so they reach the server as-is)
    from pillow_heif import register_heif_opener

    register_heif_opener()
except ImportError:  # pragma: no cover
    pass

# the longest edge, the JPEG quality and the biggest upload are in «الإعدادات العامة» (general.py)
Image.MAX_IMAGE_PIXELS = 60_000_000  # refuse decompression bombs


class InvalidImage(ValueError):
    pass


def check_pixels(img):
    """Refuses a picture too big to open (Pillow itself only warns until it is twice this size)."""
    if img.width * img.height > Image.MAX_IMAGE_PIXELS:
        raise InvalidImage("أبعاد الصورة أكبر من المسموح")


def shrink(upload):
    """Return (ContentFile jpeg, original_size). Raises InvalidImage."""
    from .general import current
    s = current()
    original_size = upload.size
    if original_size > s.upload_mb * 1024 * 1024:
        raise InvalidImage(f"الصورة أكبر من {s.upload_mb} ميجا")
    try:
        img = Image.open(upload)
        check_pixels(img)
        img.load()
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise InvalidImage("الملف مش صورة صالحة")

    img = ImageOps.exif_transpose(img)  # respect phone rotation, then drop EXIF (location etc.)
    if img.mode not in ("RGB", "L"):
        background = Image.new("RGB", img.size, "white")
        rgba = img.convert("RGBA")
        background.paste(rgba, mask=rgba.split()[-1])
        img = background
    img.thumbnail((s.image_side, s.image_side), Image.LANCZOS)

    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=s.image_quality, optimize=True, progressive=True)
    return ContentFile(buf.getvalue(), name=f"{uuid.uuid4().hex}.jpg"), original_size


def small_copy(photo, side):
    """The path of a small JPEG copy of a stored photo, made the first time it is asked for (kept in MEDIA_ROOT/thumbs)."""
    from pathlib import Path

    from django.conf import settings

    src = Path(photo.image.path)
    dst = Path(settings.MEDIA_ROOT) / "thumbs" / f"{src.stem}_{side}.jpg"
    if not dst.exists() or dst.stat().st_mtime < src.stat().st_mtime:
        dst.parent.mkdir(parents=True, exist_ok=True)
        with Image.open(src) as img:
            img = img.convert("RGB")
            img.thumbnail((side, side), Image.LANCZOS)
            # written beside it, then put in its place: somebody else asking now never gets half a picture
            half = dst.with_name(f"{uuid.uuid4().hex}.tmp")
            img.save(half, "JPEG", quality=70, optimize=True)
            half.replace(dst)
    return dst


def report_thumb(photo, side=700):
    """Small copy of a stored photo for PDF reports. Returns a file:// URI."""
    return small_copy(photo, side).resolve().as_uri()
