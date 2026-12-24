"""The app's name, color and logo, set in «الإعدادات العامة › اسم البرنامج واللوجو» (GeneralSettings):
what the pages, the PDF reports, the phone's home-screen icon and the web manifest show.

With no logo uploaded, the pages show the plain shield drawn in the templates and the phone gets the plain icons in
quality/static/quality/brand/icons/. With a logo, the icons are made from it the first time they are asked for and
kept in MEDIA_ROOT/brand/ (made again when another logo is uploaded)."""
import json
from pathlib import Path

from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.http import FileResponse, Http404, HttpResponse
from django.urls import reverse
from django.views.decorators.http import require_GET
from PIL import Image

from . import general

DEFAULT_ICONS = Path(__file__).resolve().parent / "static" / "quality" / "brand" / "icons"

# icon name -> (side in pixels, share of the side the logo may use). Android crops the maskable one to a circle.
ICONS = {
    "icon-192": (192, 0.78),
    "icon-512": (512, 0.78),
    "maskable-512": (512, 0.60),
    "apple-touch-icon": (180, 0.80),
    "favicon-32": (32, 0.92),
}


# what Pillow raises for a damaged picture
BROKEN = (OSError, ValueError, SyntaxError, Image.DecompressionBombError)


def app_name():
    return general.current().app_name or "إدارة الجودة"


def _logo_path():
    """The uploaded logo on disk, or None."""
    logo = general.current().logo
    if not logo:
        return None
    path = Path(logo.path)
    return path if path.exists() else None


def _made_folder(logo):
    """Where the copies made from this logo are kept: a new folder for each upload, so an old copy is never used."""
    folder = Path(settings.MEDIA_ROOT) / "brand" / f"made-{int(logo.stat().st_mtime)}"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _trimmed(logo):
    """The logo without its empty margins, so the margins don't make it look small."""
    im = Image.open(logo).convert("RGBA")
    box = im.getchannel("A").getbbox()
    return im.crop(box) if box else im


def _square(logo, side, fill):
    """The logo centered on a white square."""
    canvas = Image.new("RGBA", (side, side), "white")
    im = _trimmed(logo)
    im.thumbnail((int(side * fill), int(side * fill)), Image.LANCZOS)
    canvas.alpha_composite(im, ((side - im.width) // 2, (side - im.height) // 2))
    return canvas.convert("RGB")


def icon_file(name):
    """The file of one home-screen icon: made from the uploaded logo, or the plain one."""
    logo = _logo_path()
    if logo is None:
        return DEFAULT_ICONS / f"{name}.png"
    try:
        out = _made_folder(logo) / f"{name}.png"
        if not out.exists():
            side, fill = ICONS[name]
            _square(logo, side, fill).save(out, "PNG")
    except BROKEN:
        return DEFAULT_ICONS / f"{name}.png"
    return out


def _web_logo():
    """A web-sized copy of the uploaded logo (at most 300 pixels), or None."""
    logo = _logo_path()
    if logo is None:
        return None
    try:
        web = _made_folder(logo) / "logo-web.png"
        if not web.exists():
            im = _trimmed(logo)
            im.thumbnail((300, 300), Image.LANCZOS)
            im.save(web, "PNG")
    except BROKEN:   # a damaged file: the plain shield, not an error on every page
        return None
    return web


def brand_logo():
    """The logo for the pages (a URL) and for the PDF reports (a file:// path), or None for the plain shield."""
    web = _web_logo()
    if web is None:
        return {"brand_logo": None, "brand_logo_file": None}
    return {"brand_logo": reverse("brand_logo") + f"?v={int(web.stat().st_mtime)}", "brand_logo_file": web.as_uri()}


def context():
    """What every page gets: the name, the color, the logo and the icons' version (so a new logo shows at once)."""
    s = general.current()
    logo = _logo_path()
    return {"app_name": app_name(), "theme_color": s.theme_color or "#0d7f63",
            "brand_version": int(logo.stat().st_mtime) if logo else 0, **brand_logo()}


def _image(path):
    resp = FileResponse(open(path, "rb"), content_type="image/png")
    resp["Cache-Control"] = "public, max-age=86400"   # the pages add ?v=… so a new logo is fetched at once
    return resp


@login_not_required   # the login page and the phone's home screen need them before anyone signs in
@require_GET
def icon(request, name):
    if name not in ICONS:
        raise Http404
    return _image(icon_file(name))


@login_not_required
@require_GET
def logo(request):
    web = _web_logo()
    if web is None:
        raise Http404
    return _image(web)


@login_not_required
@require_GET
def manifest(request):
    """The web manifest: the app's name and icons on the phone's home screen."""
    version = context()["brand_version"]
    name = app_name()

    def src(icon_name):
        return reverse("brand_icon", args=[icon_name]) + f"?v={version}"

    body = {
        "name": name, "short_name": name, "lang": "ar", "dir": "rtl",
        "start_url": "/", "scope": "/", "display": "standalone",
        "background_color": "#ffffff", "theme_color": general.current().theme_color or "#0d7f63",
        "icons": [
            {"src": src("icon-192"), "sizes": "192x192", "type": "image/png"},
            {"src": src("icon-512"), "sizes": "512x512", "type": "image/png"},
            {"src": src("maskable-512"), "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
    }
    resp = HttpResponse(json.dumps(body, ensure_ascii=False), content_type="application/manifest+json")
    resp["Cache-Control"] = "no-cache"
    return resp
