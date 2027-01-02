"""Service worker for the installable app: keeps the app files, an empty evaluation form per branch, the latest visits and
the corrective actions to write on the phone, so they open with no connection. Drafts and the upload queue live in
offline.js."""
import hashlib
from pathlib import Path

from django.contrib.auth.decorators import login_not_required
from django.http import HttpResponse
from django.templatetags.static import static
from django.views.decorators.http import require_GET

STATIC = Path(__file__).resolve().parent / "static" / "quality"
# files the form needs, with the same ?v= the pages use (bump both together)
ASSET_VERSIONS = {"base.css": "11", "pages.css": "21", "features.css": "21", "entry.js": "26", "entry-staff.js": "1", "hr.css": "1", "entry-photos.js": "5", "photo-shrink.js": "1", "photo-picker.js": "5", "photo-viewer.js": "2", "photo-draw.js": "1",
                  "entry-save.js": "8", "capa.css": "6", "capa.js": "9", "capa-boxes.js": "1", "capa-offline.js": "3", "offline.js": "12", "offline-visits.js": "4", "geo.js": "6", "push.js": "3",
                  "contact-pick.js": "1", "exports.js": "4", "builder.js": "1",
                  "followup.css": "9", "order-list.js": "1", "verify.js": "2", "by-time.css": "2", "claims.css": "7", "claims-charge.css": "1", "claims-charge.js": "1", "legal.css": "1", "legal-form.js": "1", "complaint.css": "1", "complaint-filters.css": "1", "claims-form.js": "2", "maint.css": "1", "capa-follow.css": "2", "report-days.css": "1",
                  "settings.css": "4", "settings.js": "2", "account-menu.css": "2", "account-menu.js": "1",
                  "main-menu.css": "3", "main-menu.js": "1", "menu-order.js": "1",
                  "toasts.js": "3", "unsaved.js": "1", "field-errors.js": "1", "util.css": "1",
                  "motion.css": "2", "motion.js": "2", "live-filter.js": "2", "easier.css": "3", "changes.js": "1",
                  "entry-next.js": "1", "quick-search.js": "2", "quick-approve.js": "2", "live.js": "2", "ahead.js": "1",
                  "tips.js": "1", "bakery.css": "3", "stockouts.css": "7", "stockouts.js": "6", "capa-answers.js": "1", "passkeys.js": "1", "passkeys.css": "1",
                  "sheet.css": "1", "sheet.js": "1", "skeleton.css": "1", "skeleton.js": "1", "haptics.js": "1", "guides.css": "1", "guides.js": "1", "notifications.js": "1",
                  "spelling-fix.css": "1", "spelling-fix.js": "1"}
SW_FILES = ["sw.js", "sw-visits.js", "sw-capa.js", "sw-ahead.js"]   # the service worker's parts, joined in this order into /sw.js
PRECACHE = [
    *(static(f"quality/{name}") + f"?v={v}" for name, v in ASSET_VERSIONS.items()),
    # the app's icons and manifest (quality/brand.py) are fetched by the pages themselves, with the logo's version
]


def asset_url(name):
    return static(f"quality/{name}") + f"?v={ASSET_VERSIONS[name]}"


def _version():
    h = hashlib.sha256()
    for path in [STATIC / n for n in (*SW_FILES, *ASSET_VERSIONS)]:
        try:
            h.update(path.read_bytes())
        except OSError:
            pass
    return h.hexdigest()[:12]


@login_not_required
@require_GET
def service_worker(request):
    import json

    body = "\n".join((STATIC / name).read_text(encoding="utf-8") for name in SW_FILES)
    body = body.replace("__VERSION__", _version()).replace("__PRECACHE__", json.dumps(PRECACHE))
    resp = HttpResponse(body, content_type="application/javascript; charset=utf-8")
    resp["Cache-Control"] = "no-cache"        # the browser checks for a new worker on every visit
    resp["Service-Worker-Allowed"] = "/"
    return resp
