"""The page people see while a new version is being installed («جاري تحديث البرنامج»), instead of nginx's bare error.

The app itself is stopped at that moment, so it can't answer: it writes the page as a file beforehand, and nginx sends
that file when the app doesn't answer (deploy/nginx/default.conf). It is written each time the app starts
(`manage.py write_updating_page`, from deploy/docker-entrypoint.sh) and when «الإعدادات العامة» are saved."""
import base64
import logging
import os
from pathlib import Path

from django.conf import settings
from django.template.loader import render_to_string

from . import brand, general

log = logging.getLogger(__name__)


def page_file():
    """In the photos' folder, because it is the one folder that both the app and nginx see."""
    return Path(settings.MEDIA_ROOT) / "updating" / "page.html"


def _logo_inside_the_page():
    """The logo written into the page itself: nothing can be fetched from the app while it is stopped."""
    web = brand.web_logo()
    return "data:image/png;base64," + base64.b64encode(web.read_bytes()).decode() if web else ""


def page():
    """The whole page as text, with the words from the settings."""
    s = general.current()
    return render_to_string("quality/updating.html", {
        "app_name": brand.app_name(), "theme_color": s.theme_color, "logo": _logo_inside_the_page(),
        "title": s.update_title, "text": s.update_text, "sent_text": s.update_sent_text, "seconds": s.update_seconds})


def write():
    """Writes the page for nginx. A failure is only logged: it must never stop the app or the saving of settings."""
    if not settings.MEDIA_ACCEL_PREFIX:   # no nginx in front (a developer's computer, the tests): nobody reads the file
        return False
    path = page_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # written beside it and then swapped, so nginx never sends half a page
        part = path.with_suffix(".part")
        part.write_text(page(), encoding="utf-8")
        part.chmod(0o644)   # nginx is another user
        os.replace(part, path)
    except OSError:
        log.exception("the «updating» page could not be written")
        return False
    return True
