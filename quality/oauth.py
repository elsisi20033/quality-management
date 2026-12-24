"""OAuth 2.1 authorization server for the remote MCP connector.

Flow (what Claude does when someone adds the MCP link):
  1. Claude calls /mcp -> 401 pointing at /.well-known/oauth-protected-resource/mcp
  2. reads /.well-known/oauth-authorization-server, registers itself at /oauth/register
  3. opens /oauth/authorize in the browser -> the person logs in to this app and clicks "Allow"
     (only users with MCP permission can allow)
  4. exchanges the code at /oauth/token (PKCE S256), then uses the access token on /mcp
Tokens are stored hashed; the system admin can disconnect any connection from the API & MCP page.
"""
import base64
import datetime
import hashlib
import json
import secrets
import urllib.request
from urllib.parse import urlencode, urlparse

from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.core.cache import cache
from django.db import transaction
from django.http import HttpResponseRedirect, JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from . import brand
from .models import OAuthClient, OAuthCode, OAuthToken
from .permissions import allowed_branches, can, can_mcp, role_of
from .security import client_ip

SCOPE = "quality.read"
WRITE_SCOPE = "quality.write"   # save_monthly_summary only; asked for and shown on its own on the consent page
SCOPES = [SCOPE, WRITE_SCOPE]
CODE_TTL = datetime.timedelta(minutes=10)
ACCESS_TTL = datetime.timedelta(hours=1)
REFRESH_TTL = datetime.timedelta(days=30)


def issuer():
    origins = [o for o in getattr(settings, "CSRF_TRUSTED_ORIGINS", []) if o.startswith("https://")]
    return getattr(settings, "MCP_ISSUER", "") or (origins[0] if origins else "http://127.0.0.1:8000")


def resource_url():
    return issuer() + "/mcp"


def _h(v):
    return hashlib.sha256(v.encode()).hexdigest()


def _json(data, status=200):
    r = JsonResponse(data, status=status, json_dumps_params={"ensure_ascii": False})
    r["Cache-Control"] = "no-store"
    r["Access-Control-Allow-Origin"] = "*"
    return r


REGISTER_PER_HOUR = 50   # new Claude connections set up per hour, all users together
REGISTER_PER_ADDRESS = 10   # and from one address, so one caller can't use them all up


def _err(code, desc, status=400):
    return _json({"error": code, "error_description": desc}, status)


def _redirect_ok(uri):
    """https anywhere, or http only back to this machine (Claude Code / desktop apps use a localhost callback)."""
    try:
        u = urlparse(uri)
    except ValueError:
        return False
    if u.fragment or not u.netloc:
        return False
    return u.scheme == "https" or (u.scheme == "http" and u.hostname in ("localhost", "127.0.0.1", "::1"))


# ------------------------------------------------------------------ discovery

@login_not_required
@require_GET
def protected_resource(request):
    return _json({"resource": resource_url(), "authorization_servers": [issuer()],
                  "scopes_supported": SCOPES, "bearer_methods_supported": ["header"],
                  "resource_name": brand.app_name()})


@login_not_required
@require_GET
def authorization_server(request):
    base = issuer()
    return _json({
        "issuer": base,
        "authorization_endpoint": base + "/oauth/authorize",
        "token_endpoint": base + "/oauth/token",
        "registration_endpoint": base + "/oauth/register",
        "scopes_supported": SCOPES,
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": ["none"],
        "client_id_metadata_document_supported": True,
    })


# ------------------------------------------------------------------ dynamic client registration (RFC 7591)

@login_not_required
@csrf_exempt
@require_POST
def register(request):
    try:
        body = json.loads(request.body or b"{}")
    except ValueError:
        return _err("invalid_client_metadata", "body must be JSON")
    uris = body.get("redirect_uris")
    if not isinstance(uris, list) or not uris or len(uris) > 5 or not all(
            isinstance(u, str) and len(u) < 500 and _redirect_ok(u) for u in uris):
        return _err("invalid_redirect_uri", "redirect_uris must be https (or http://localhost) URLs")
    # anyone may register, so: forget registrations that never connected, and cap new ones per hour, for one
    # address and for the whole server
    # shortcut: the count per address is kept in each server process, move it to the database if it's ever abused
    now = timezone.now()
    key = f"oauth-register:{client_ip(request)}:{now:%Y%m%d%H}"
    cache.add(key, 0, 3600)
    if cache.incr(key) > REGISTER_PER_ADDRESS:
        return _err("too_many_requests", "registration limit reached, try again later", 429)
    OAuthClient.objects.filter(client_id__startswith="mcp_", created_at__lt=now - datetime.timedelta(days=1),
                               tokens__isnull=True, oauthcode__isnull=True).delete()
    if OAuthClient.objects.filter(client_id__startswith="mcp_",
                                  created_at__gte=now - datetime.timedelta(hours=1)).count() >= REGISTER_PER_HOUR:
        return _err("too_many_requests", "registration limit reached, try again later", 429)
    name = str(body.get("client_name") or "")[:200]
    client = OAuthClient.objects.create(client_id="mcp_" + secrets.token_urlsafe(18), name=name, redirect_uris=uris)
    return _json({
        "client_id": client.client_id, "client_id_issued_at": int(client.created_at.timestamp()),
        "client_name": name, "redirect_uris": uris, "token_endpoint_auth_method": "none",
        "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"], "scope": " ".join(SCOPES),
    }, 201)


# ------------------------------------------------------------------ client lookup (registered id, or Claude's published identity)

# "Use Claude's published identity": the client_id is an https URL to a JSON document describing the client.
# We only fetch such documents from Claude's own domains, with a short timeout and size cap.
CIMD_HOSTS = ("claude.ai", "claude.com", "anthropic.com")


def _cimd_host_ok(host):
    host = (host or "").lower()
    return any(host == h or host.endswith("." + h) for h in CIMD_HOSTS)


def get_client(client_id):
    if not client_id:
        return None
    client = OAuthClient.objects.filter(client_id=client_id).first()
    if client or not client_id.startswith("https://"):
        if client and client_id.startswith("https://") and \
                (timezone.now() - client.created_at) > datetime.timedelta(days=1):
            client = _fetch_cimd(client_id, refresh=client) or client
        return client
    return _fetch_cimd(client_id)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None   # the address was checked; one it sends us to wasn't


_open = urllib.request.build_opener(_NoRedirect).open


def _fetch_cimd(url, refresh=None):
    u = urlparse(url)
    if u.scheme != "https" or not _cimd_host_ok(u.hostname) or u.port not in (None, 443) or len(url) > 500:
        return None
    try:
        req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "quality-app-oauth"})
        with _open(req, timeout=5) as resp:
            doc = json.loads(resp.read(65536))
    except Exception:
        return None
    uris = doc.get("redirect_uris") if isinstance(doc, dict) else None
    if doc.get("client_id") != url or not isinstance(uris, list) or not uris or not all(
            isinstance(x, str) and _redirect_ok(x) for x in uris[:10]):
        return None
    name = str(doc.get("client_name") or "Claude")[:200]
    if refresh:
        refresh.name, refresh.redirect_uris = name, uris[:10]
        refresh.save(update_fields=["name", "redirect_uris"])
        return refresh
    client, _ = OAuthClient.objects.update_or_create(client_id=url, defaults={"name": name, "redirect_uris": uris[:10]})
    return client


# ------------------------------------------------------------------ authorize (the person logs in and allows)

def _params(src):
    keys = ("response_type", "client_id", "redirect_uri", "code_challenge", "code_challenge_method", "state",
            "scope", "resource")
    return {k: src.get(k, "") for k in keys}


def _back(redirect_uri, **q):
    sep = "&" if "?" in redirect_uri else "?"
    return HttpResponseRedirect(redirect_uri + sep + urlencode({k: v for k, v in q.items() if v}))


def authorize(request):
    p = _params(request.POST if request.method == "POST" else request.GET)
    client = get_client(p["client_id"])
    # never redirect anywhere we can't trust: show the error on our own page instead
    if not client or p["redirect_uri"] not in client.redirect_uris:
        return render(request, "quality/oauth_authorize.html", {"bad": "الطلب ده مش صحيح (التطبيق مش متسجل أو "
                                                                     "لينك الرجوع مش مطابق)."}, status=400)
    if p["response_type"] != "code" or p["code_challenge_method"] != "S256" or not (43 <= len(p["code_challenge"]) <= 128):
        return _back(p["redirect_uri"], error="invalid_request",
                     error_description="response_type=code and PKCE S256 are required", state=p["state"])
    if p["resource"] and p["resource"].rstrip("/") != resource_url():
        return _back(p["redirect_uri"], error="invalid_target", state=p["state"])

    allowed = can_mcp(request.user)
    # writing is offered only when the app asked for it and the person may do it themselves
    writes = WRITE_SCOPE in p["scope"].split() and can(request.user, "digest.edit")
    if request.method == "POST":
        if request.POST.get("decision") != "allow" or not allowed:
            return _back(p["redirect_uri"], error="access_denied", state=p["state"])
        code = secrets.token_urlsafe(32)
        OAuthCode.objects.create(
            code_hash=_h(code), client=client, user=request.user, redirect_uri=p["redirect_uri"],
            code_challenge=p["code_challenge"],
            scope=" ".join(SCOPES) if writes and request.POST.get("write") == "1" else SCOPE, resource=resource_url(),
            expires_at=timezone.now() + CODE_TTL)
        return _back(p["redirect_uri"], code=code, state=p["state"], iss=issuer())

    branches = list(allowed_branches(request.user).values_list("name", flat=True))
    host = urlparse(p["redirect_uri"]).hostname
    return render(request, "quality/oauth_authorize.html", {
        # anyone can register an app under any name: only the address it goes back to says it is Claude
        "is_claude": _cimd_host_ok(host), "on_this_device": host in ("localhost", "127.0.0.1", "::1"), "writes": writes,
        "client": client, "p": p, "allowed": allowed, "branches": branches,
        "redirect_host": host, "role": role_of(request.user),
    })


# ------------------------------------------------------------------ token

def _issue(token=None, **fields):
    access, refresh = "mcpa_" + secrets.token_urlsafe(32), "mcpr_" + secrets.token_urlsafe(32)
    now = timezone.now()
    values = dict(access_hash=_h(access), refresh_hash=_h(refresh), access_expires_at=now + ACCESS_TTL,
                  refresh_expires_at=now + REFRESH_TTL, **fields)
    if token is None:
        token = OAuthToken.objects.create(**values)
    else:
        for k, v in values.items():
            setattr(token, k, v)
        token.save()
    return _json({"access_token": access, "token_type": "Bearer", "expires_in": int(ACCESS_TTL.total_seconds()),
                  "refresh_token": refresh, "scope": token.scope or SCOPE})


def _pkce_ok(verifier, challenge):
    if not verifier or not (43 <= len(verifier) <= 128):
        return False
    digest = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return secrets.compare_digest(digest, challenge)


@login_not_required
@csrf_exempt
@require_POST
def token(request):
    g = request.POST
    grant = g.get("grant_type")
    client = get_client(g.get("client_id", ""))
    if not client:
        return _err("invalid_client", "unknown client_id", 401)
    with transaction.atomic():
        if grant == "authorization_code":
            code = OAuthCode.objects.select_for_update().filter(code_hash=_h(g.get("code", "")),
                                                                 client=client).first()
            if not code or code.used or code.expires_at < timezone.now():
                return _err("invalid_grant", "code is invalid, used or expired")
            code.used = True
            code.save(update_fields=["used"])
            if code.redirect_uri != g.get("redirect_uri") or not _pkce_ok(g.get("code_verifier", ""),
                                                                          code.code_challenge):
                return _err("invalid_grant", "redirect_uri or code_verifier mismatch")
            if not can_mcp(code.user):
                return _err("access_denied", "this account no longer has MCP permission", 403)
            return _issue(client=client, user=code.user, scope=code.scope, resource=code.resource)
        if grant == "refresh_token":
            tok = OAuthToken.objects.select_for_update().filter(refresh_hash=_h(g.get("refresh_token", "")),
                                                                 client=client, revoked=False).first()
            if not tok or tok.refresh_expires_at < timezone.now():
                return _err("invalid_grant", "refresh token is invalid or expired")
            if not can_mcp(tok.user):
                tok.revoked = True
                tok.save(update_fields=["revoked"])
                return _err("access_denied", "this account no longer has MCP permission", 403)
            return _issue(tok)   # rotate both tokens
    return _err("unsupported_grant_type", "use authorization_code or refresh_token")


def user_for_access_token(raw):
    """Used by the MCP service: the user behind a valid, unexpired, unrevoked access token (or None)."""
    tok = (OAuthToken.objects.select_related("user", "user__profile", "client")
           .filter(access_hash=_h(raw), revoked=False).first())
    if not tok or tok.access_expires_at < timezone.now() or not can_mcp(tok.user):
        return None, None
    now = timezone.now()
    if not tok.last_used_at or now - tok.last_used_at > datetime.timedelta(minutes=1):
        OAuthToken.objects.filter(pk=tok.pk).update(last_used_at=now)
    return tok, tok.user

