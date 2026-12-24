"""The OpenAPI description and the «مفاتيح الـAPI» documentation page."""
from django.contrib import messages  # noqa: E402
from django.contrib.auth import get_user_model  # noqa: E402
from django.shortcuts import redirect, render  # noqa: E402
from django.urls import reverse
from django.utils import timezone

from ..models import REPORT_LABELS, ApiToken, Branch, Evaluation
from ..permissions import can_mcp  # noqa: E402
from .core import MAX_LIMIT, TYPE_LABELS, _json, endpoint


@endpoint
def openapi(request):
    return _json(openapi_spec(request.build_absolute_uri("/api/v1")))


def openapi_spec(server):
    from ..api_more import openapi_paths
    date_p = lambda n, d: {"name": n, "in": "query", "schema": {"type": "string", "format": "date"}, "description": d}
    branch_p = {"name": "branch", "in": "query", "schema": {"type": "integer"}, "description": "branch id"}
    ok = {"200": {"description": "OK (JSON)"}, "401": {"description": "missing / invalid key"}}
    report_p = {"name": "report", "in": "query", "schema": {"type": "string", "enum": list(REPORT_LABELS),
                                                            "default": "quality"},
                "description": "quality = quality evaluation (0/1/2), maintenance = weekly maintenance report "
                               "(0/1/2), visit = branch visit by branch/operations managers (1/2/3); reports added "
                               "in the app have keys like r4 (see `report_types` on the API root; a checklist is "
                               "rated 1 = done / 0 = not done)"}
    return {
        "openapi": "3.0.3",
        "info": {"title": "Quality management API", "version": "1",
                 "description": "Read-only. Send `Authorization: Bearer <key>`."},
        "servers": [{"url": server}],
        "components": {"securitySchemes": {"bearer": {"type": "http", "scheme": "bearer"}}},
        "security": [{"bearer": []}],
        "paths": {
            "/branches": {"get": {"summary": "Branches with type and evaluation counts", "parameters": [
                {"name": "active", "in": "query", "schema": {"type": "boolean"}}], "responses": ok}},
            "/items": {"get": {"summary": "Active checklist items and their score per location type", "parameters": [
                {"name": "type", "in": "query", "schema": {"type": "string", "enum": list(TYPE_LABELS)}}, report_p],
                "responses": ok}},
            "/evaluations": {"get": {"summary": "Reports with score, percent and where they were saved "
                                                "(quality, weekly maintenance, or branch visits rated 1-3)",
                                     "parameters": [report_p, branch_p, date_p("from", "from date (inclusive)"), date_p("to", "to date (inclusive)"),
                {"name": "order", "in": "query", "schema": {"type": "string", "enum": ["new", "old"]}},
                {"name": "limit", "in": "query", "schema": {"type": "integer", "default": 100, "maximum": MAX_LIMIT}},
                {"name": "offset", "in": "query", "schema": {"type": "integer", "default": 0}}], "responses": ok}},
            "/evaluations/{id}": {"get": {"summary": "One evaluation: sections, every item, notes, photo URLs, edit "
                                                     "history, approval and each problem's corrective action",
                                          "parameters": [{"name": "id", "in": "path", "required": True,
                                                          "schema": {"type": "integer"}}],
                                          "responses": ok | {"404": {"description": "not found"}}}},
            "/report": {"get": {"summary": "Visit report: per-branch summary, problems (recurring/open/improved), "
                                           "cross-branch problems. Defaults to this month.",
                                "parameters": [report_p, branch_p, date_p("from", "default: 1st of this month"),
                                               date_p("to", "default: today")], "responses": ok}},
            "/shifts": {"get": {"summary": "Shifts on one day: who was on shift, when, last location (branch, "
                                           "inside or distance) and the branches they were in",
                                "parameters": [date_p("date", "default: today")], "responses": ok}},
            "/photos/{id}": {"get": {"summary": "Photo file (JPEG)", "parameters": [
                {"name": "id", "in": "path", "required": True, "schema": {"type": "integer"}}],
                "responses": {"200": {"description": "image/jpeg"}}}},
            **openapi_paths(),
        },
    }


def _base_url(request):
    from django.conf import settings
    origins = [o for o in getattr(settings, "CSRF_TRUSTED_ORIGINS", []) if o.startswith("https://")]
    return (origins[0] if origins else request.build_absolute_uri("/").rstrip("/")) + "/api/v1"


def docs(request):
    """API keys and MCP. Anyone who may connect Claude may also make API keys for themselves: a key sees with its
    user's permissions, like the MCP. «مفاتيح الـAPI» lets someone see every key and connection, make keys for
    other people (يعدّل) and stop / delete any of them (يمسح); without it, a person sees their own only."""
    from django.core.exceptions import PermissionDenied

    from ..accounts import _outranks
    from ..models import OAuthToken
    from ..permissions import can
    full = can(request.user, "api.view")
    mine = request.user.is_authenticated and can_mcp(request.user)
    if not full and not mine:
        raise PermissionDenied
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create":
            owner = request.user
            if request.POST.get("user", "").isdigit() and int(request.POST["user"]) != request.user.pk:
                if not can(request.user, "api.edit"):
                    raise PermissionDenied
                owner = get_user_model().objects.filter(pk=int(request.POST["user"]), is_active=True).first()
                # a key reads with its owner's permissions, so not for an account stronger than the maker's
                if owner is None or not can_mcp(owner) or _outranks(owner, request.user):
                    raise PermissionDenied
            elif not (mine or can(request.user, "api.edit")):
                raise PermissionDenied
            name = " ".join(request.POST.get("name", "").split())[:80]
            if not name:
                messages.error(request, "اكتب اسم للمفتاح (مثلاً: Claude MCP أو Power BI).")
            else:
                tok, key = ApiToken.issue(name, request.user, owner)
                request.session["new_api_key"] = {"id": tok.pk, "key": key}
                messages.success(request, f"اتعمل مفتاح «{name}». انسخه دلوقتي، مش هيظهر تاني.")
            return redirect(reverse("api_docs") + "#keys")
        need = "api.delete" if action in ("delete", "disconnect") else "api.edit"
        if action == "disconnect":
            conn = OAuthToken.objects.select_related("user", "client").filter(pk=request.POST.get("id")).first()
            if conn and not (conn.user_id == request.user.pk or can(request.user, need)):
                raise PermissionDenied
            if conn:
                conn.revoked = True
                conn.save(update_fields=["revoked"])
                messages.success(request, f"اتفصل ربط «{conn.client}» لـ{conn.user.first_name or conn.user.username}.")
        else:
            tok = ApiToken.objects.filter(pk=request.POST.get("id")).first()
            if tok and not ((mine and tok.user_id == request.user.pk) or can(request.user, need)):
                raise PermissionDenied
            if tok and action == "toggle" and not tok.active and _outranks(tok.user, request.user):
                raise PermissionDenied   # turning on a stronger account's key is the same as making one
            if tok and action == "toggle":
                tok.active = not tok.active
                tok.save(update_fields=["active"])
                messages.success(request, f"المفتاح «{tok.name}» {'اتفعّل' if tok.active else 'اتوقف'}.")
            elif tok and action == "delete":
                tok.delete()
                messages.success(request, f"المفتاح «{tok.name}» اتمسح.")
        return redirect(reverse("api_docs") + ("#keys" if action != "disconnect" else "#mcp"))
    from .. import oauth
    connections = (OAuthToken.objects.filter(revoked=False, refresh_expires_at__gt=timezone.now())
                   .select_related("user", "client"))
    tokens = ApiToken.objects.select_related("created_by", "user")
    if not full:
        connections, tokens = connections.filter(user=request.user), tokens.filter(user=request.user)
    mcp_users = [u for u in get_user_model().objects.filter(is_active=True).select_related("profile").order_by(
        "first_name", "username") if can_mcp(u)] if full else []
    new_key = request.session.pop("new_api_key", None)
    base = _base_url(request)
    return render(request, "quality/api_docs.html", {
        "mcp_only": not full, "can_make": mine or can(request.user, "api.edit"),
        "pick_owner": can(request.user, "api.edit"),
        "key_owners": [u for u in mcp_users if not _outranks(u, request.user)],
        "tokens": tokens, "new_key": new_key, "base": base,
        "connections": connections, "mcp_url": oauth.resource_url(), "mcp_users": mcp_users,
        "lan_base": request.build_absolute_uri("/api/v1"),
        "spec": openapi_spec(base), "mcp_path": __import__("pathlib").Path(__file__).resolve().parents[2] / "mcp_server",
        "branch_sample": Branch.objects.order_by("order", "id").first(),
        "eval_sample": Evaluation.objects.order_by("-date").first(),
    })
