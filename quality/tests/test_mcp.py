"""The Claude (MCP) connection: OAuth sign-in, who Claude acts as, and photos."""
import datetime

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone

from ..models import (
    Branch,
    Evaluation,
    EvaluationLine,
    LinePhoto,
    Profile,
)
from .helpers import TMP_MEDIA, LoggedIn, big_photo, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class McpOAuthTests(LoggedIn):
    """Remote MCP connector: OAuth registration -> consent -> token -> refresh, with per-user permission."""

    def setUp(self):
        import base64
        import hashlib
        import secrets
        self.br = Branch.objects.create(name="فرع 1")
        self.verifier = secrets.token_urlsafe(48)
        self.challenge = base64.urlsafe_b64encode(hashlib.sha256(self.verifier.encode()).digest()).rstrip(b"=").decode()
        r = self.client.post("/oauth/register", data='{"client_name": "Claude", "redirect_uris": '
                             '["https://claude.ai/api/mcp/auth_callback"]}', content_type="application/json")
        self.assertEqual(r.status_code, 201)
        self.client_id = r.json()["client_id"]
        self.user = User.objects.create_user("insp", password="x")
        self.profile = Profile.objects.create(user=self.user, role="inspector", mcp_access=True)
        self.profile.branches.set([self.br])

    def auth_params(self, **over):
        from .. import oauth
        return {"response_type": "code", "client_id": self.client_id,
                "redirect_uri": "https://claude.ai/api/mcp/auth_callback", "code_challenge": self.challenge,
                "code_challenge_method": "S256", "state": "st", "scope": "quality.read",
                "resource": oauth.resource_url(), **over}

    def get_code(self, user=None):
        from urllib.parse import parse_qs, urlparse
        self.client.force_login(user or self.user)
        r = self.client.post("/oauth/authorize", {**self.auth_params(), "decision": "allow"})
        self.assertEqual(r.status_code, 302)
        q = parse_qs(urlparse(r["Location"]).query)
        return q.get("code", [None])[0], q

    def exchange(self, code, verifier=None):
        self.client.logout()
        return self.client.post("/oauth/token", {"grant_type": "authorization_code", "code": code,
                                                 "client_id": self.client_id, "code_verifier": verifier or self.verifier,
                                                 "redirect_uri": "https://claude.ai/api/mcp/auth_callback"})

    def test_metadata_public(self):
        self.client.logout()
        d = self.client.get("/.well-known/oauth-authorization-server").json()
        self.assertEqual(d["code_challenge_methods_supported"], ["S256"])
        self.assertTrue(self.client.get("/.well-known/oauth-protected-resource/mcp").json()["resource"].endswith("/mcp"))

    def test_password_change_ends_claude_connections(self):
        from .. import oauth
        code, _ = self.get_code()
        tok = self.exchange(code).json()
        self.user.set_password("Old-Pass-123")
        self.user.save()
        self.client.force_login(self.user)
        r = self.client.post("/password/", {"old_password": "Old-Pass-123", "new_password1": "New-Pass-98765",
                                            "new_password2": "New-Pass-98765"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(oauth.user_for_access_token(tok["access_token"]), (None, None))
        r = self.client.post("/oauth/token", {"grant_type": "refresh_token", "refresh_token": tok["refresh_token"],
                                              "client_id": self.client_id})
        self.assertEqual(r.status_code, 400)

    def test_registration_is_capped_and_unused_ones_expire(self):
        from unittest import mock

        from ..models import OAuthClient
        body = '{"client_name": "x", "redirect_uris": ["https://claude.ai/api/mcp/auth_callback"]}'
        stale = OAuthClient.objects.create(client_id="mcp_stale", redirect_uris=["https://claude.ai/cb"])
        OAuthClient.objects.filter(pk=stale.pk).update(created_at=timezone.now() - datetime.timedelta(days=2))
        with mock.patch("quality.oauth.REGISTER_PER_HOUR", 2):   # setUp already registered one this hour
            self.assertEqual(self.client.post("/oauth/register", data=body, content_type="application/json")
                             .status_code, 201)
            self.assertEqual(self.client.post("/oauth/register", data=body, content_type="application/json")
                             .status_code, 429)
        self.assertFalse(OAuthClient.objects.filter(pk=stale.pk).exists())
        r = self.client.post("/oauth/register", data='{"redirect_uris": ["https://a.example/' + "x" * 600 + '"]}',
                             content_type="application/json")
        self.assertEqual(r.status_code, 400)

    def test_one_address_cannot_use_up_the_registrations(self):
        from unittest import mock

        from django.core.cache import cache
        cache.clear()
        body = '{"client_name": "x", "redirect_uris": ["https://claude.ai/api/mcp/auth_callback"]}'
        with mock.patch("quality.oauth.REGISTER_PER_ADDRESS", 1):
            codes = [self.client.post("/oauth/register", data=body, content_type="application/json",
                                      REMOTE_ADDR=ip).status_code for ip in ("41.1.1.1", "41.1.1.1", "41.1.1.2")]
        cache.clear()
        self.assertEqual(codes, [201, 429, 201])

    def test_page_names_claude_only_for_claudes_own_address(self):
        from ..models import OAuthClient
        self.client.force_login(self.user)
        page = self.client.get("/oauth/authorize", self.auth_params()).content.decode()
        self.assertIn("ربط Claude بحسابك", page)
        OAuthClient.objects.create(client_id="mcp_other", name="Claude", redirect_uris=["https://evil.example/cb"])
        page = self.client.get("/oauth/authorize", self.auth_params(
            client_id="mcp_other", redirect_uri="https://evil.example/cb")).content.decode()
        self.assertNotIn("ربط Claude بحسابك", page)
        self.assertIn("evil.example", page)

    def test_writing_is_given_only_when_ticked(self):
        from ..models import OAuthCode
        from .. import oauth
        self.profile.role = "quality_manager"   # has «ملخص الشهر»
        self.profile.save()
        self.client.force_login(self.user)
        params = self.auth_params(scope="quality.read quality.write")
        self.client.post("/oauth/authorize", {**params, "decision": "allow"})
        self.assertEqual(OAuthCode.objects.latest("pk").scope, oauth.SCOPE)
        self.client.post("/oauth/authorize", {**params, "decision": "allow", "write": "1"})
        self.assertEqual(OAuthCode.objects.latest("pk").scope, "quality.read quality.write")
        self.client.post("/oauth/authorize", {**self.auth_params(), "decision": "allow", "write": "1"})
        self.assertEqual(OAuthCode.objects.latest("pk").scope, oauth.SCOPE)   # not asked for

    def test_full_flow_and_refresh(self):
        from .. import oauth
        self.client.force_login(self.user)
        self.assertContains(self.client.get("/oauth/authorize", self.auth_params()), "موافق، اربط")
        code, q = self.get_code()
        self.assertEqual(q["state"], ["st"])
        r = self.exchange(code)
        self.assertEqual(r.status_code, 200)
        tok = r.json()
        _, user = oauth.user_for_access_token(tok["access_token"])
        self.assertEqual(user, self.user)
        self.assertEqual(self.exchange(code).status_code, 400)  # code is single-use
        r = self.client.post("/oauth/token", {"grant_type": "refresh_token", "refresh_token": tok["refresh_token"],
                                              "client_id": self.client_id})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(oauth.user_for_access_token(tok["access_token"]), (None, None))  # rotated
        self.assertEqual(oauth.user_for_access_token(r.json()["access_token"])[1], self.user)

    def test_bad_pkce_and_redirect(self):
        code, _ = self.get_code()
        self.assertEqual(self.exchange(code, verifier="x" * 50).status_code, 400)
        self.client.force_login(self.user)
        r = self.client.get("/oauth/authorize", self.auth_params(redirect_uri="https://evil.example/cb"))
        self.assertEqual(r.status_code, 400)  # never redirects to an unregistered URI
        r = self.client.post("/oauth/register", data='{"redirect_uris": ["http://evil.example/cb"]}',
                             content_type="application/json")
        self.assertEqual(r.status_code, 400)

    def test_permission_required_and_revocable(self):
        from .. import oauth
        from ..models import OAuthToken
        self.profile.mcp_access = False
        self.profile.save()
        self.client.force_login(self.user)
        self.assertContains(self.client.get("/oauth/authorize", self.auth_params()), "مش مسموح")
        code, q = self.get_code()
        self.assertIsNone(code)
        self.assertEqual(q["error"], ["access_denied"])
        # allowed again -> connect, then lose permission -> token stops working at once
        self.profile.mcp_access = True
        self.profile.save()
        code, _ = self.get_code()
        access = self.exchange(code).json()["access_token"]
        self.profile.mcp_access = False
        self.profile.save()
        self.assertEqual(oauth.user_for_access_token(access), (None, None))
        self.profile.mcp_access = True
        self.profile.save()
        OAuthToken.objects.update(revoked=True)
        self.assertEqual(oauth.user_for_access_token(access), (None, None))
        # system admin always allowed
        code, _ = self.get_code(self.admin_user)
        self.assertIsNotNone(code)


class ClaudeIdentityTests(LoggedIn):
    """"Use Claude's published identity": client_id is a URL to Claude's metadata document."""

    URL = "https://claude.ai/oauth/mcp-oauth-client-metadata"

    def fake_open(self, doc):
        import io
        import json
        from unittest import mock

        class R(io.BytesIO):
            def __enter__(self): return self
            def __exit__(self, *a): return False
        return mock.patch("quality.oauth._open", return_value=R(json.dumps(doc).encode()))

    def test_claude_url_client_and_other_hosts_refused(self):
        from .. import oauth
        doc = {"client_id": self.URL, "client_name": "Claude",
               "redirect_uris": ["https://claude.ai/api/mcp/auth_callback"]}
        with self.fake_open(doc) as m:
            c = oauth.get_client(self.URL)
            self.assertEqual((c.name, c.redirect_uris), ("Claude", ["https://claude.ai/api/mcp/auth_callback"]))
            self.assertEqual(m.call_count, 1)
            oauth.get_client(self.URL)          # cached: no second fetch
            self.assertEqual(m.call_count, 1)
            self.assertIsNone(oauth.get_client("https://evil.example/meta.json"))   # never fetched
            self.assertIsNone(oauth.get_client("https://claude.ai:8443/x"))
            self.assertEqual(m.call_count, 1)
        with self.fake_open({**doc, "client_id": "https://claude.ai/other"}):
            self.assertIsNone(oauth.get_client("https://claude.ai/other-doc"))      # id must match its URL
        self.assertTrue(self.client.get("/.well-known/oauth-authorization-server").json()[
            "client_id_metadata_document_supported"])


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class MediaPermissionTests(TestCase):
    """Photos are served only to users who may see the photo's branch (and only real photos)."""

    def setUp(self):
        self.gom = Branch.objects.create(name="البستان", type="sales", order=1)
        self.shorouk = Branch.objects.create(name="الشروق", type="sales", order=2)
        ev = Evaluation.objects.create(branch=self.gom, date=datetime.date(2026, 11, 1))
        line = EvaluationLine.objects.create(evaluation=ev, item_name="بند", max_score=2, rating=0)
        upload = big_photo(size=(200, 200))
        from ..images import shrink
        content, size = shrink(upload)
        self.photo = LinePhoto.objects.create(line=line, image=content, size_bytes=content.size, original_bytes=size)
        self.url = self.photo.image.url

    def login_as(self, role, branches=()):
        u = User.objects.create_user(f"u_{role}_{len(branches)}", password="x")
        p = Profile.objects.create(user=u, role=role)
        p.branches.set(branches)
        self.client.force_login(u)

    def test_anonymous_redirected(self):
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_own_branch_ok(self):
        self.login_as("inspector", [self.gom])
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "image/jpeg")
        self.assertIn("private", r["Cache-Control"])

    def test_other_branch_404(self):
        self.login_as("inspector", [self.shorouk])
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_unknown_file_and_traversal_404(self):
        self.login_as("inspector", [self.gom])
        self.assertEqual(self.client.get("/media/thumbs/x_700.jpg").status_code, 404)
        self.assertEqual(self.client.get("/media/../db.sqlite3").status_code, 404)

    @override_settings(MEDIA_ACCEL_PREFIX="/_protected_media/")
    def test_nginx_accel_redirect(self):
        self.login_as("inspector", [self.gom])
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["X-Accel-Redirect"], "/_protected_media/" + self.photo.image.name)
        self.assertEqual(r.content, b"")
        # nginx adds the caching on a photo it sent; from Django it would stick to nginx's 403 / 404 as well
        self.assertNotIn("Cache-Control", r)
