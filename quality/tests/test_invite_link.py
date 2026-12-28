"""Invite links: making an account without a password, and the person picking their own password from the link."""
from urllib.parse import quote, urlparse

from django.contrib.auth.models import User
from django.test import Client
from django.urls import reverse

from ..accounts import invite_link
from ..models import Branch, Profile
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

NEW_PASSWORD = "Qwr-8361-zmK"


class InviteLinkTests(LoggedIn):
    def setUp(self):
        self.br = Branch.objects.create(name="البستان")

    def create(self, **extra):
        data = {"full_name": "منى", "username": "mona", "role": "inspector", "branches": [self.br.pk],
                "phone": "01001234567", "is_active": "on", "invite": "on"}
        data.update(extra)
        return self.client.post(reverse("user_new"), data)

    def link_path(self):
        """The invite link's path, as the share page makes it."""
        page = self.client.get(reverse("user_share", args=[User.objects.get(username="mona").pk]))
        return urlparse(page.context["invite"]).path

    def accept(self, path, client=None, password=NEW_PASSWORD):
        return (client or Client()).post(path, {"new_password1": password, "new_password2": password})

    def test_account_made_without_password_and_share_page_has_link(self):
        r = self.create()
        u = User.objects.get(username="mona")
        self.assertFalse(u.has_usable_password())
        self.assertTrue(u.profile.awaiting_signup)
        self.assertFalse(u.profile.must_change_password)
        self.assertEqual(u.profile.role, "inspector")
        self.assertEqual(r["Location"], reverse("user_share", args=[u.pk]))
        page = self.client.get(r["Location"])
        self.assertIn("/invite/", page.context["invite"])
        self.assertIn(page.context["invite"], page.context["text"])
        self.assertContains(page, "https://wa.me/201001234567?text=")
        self.assertContains(self.client.get(reverse("users")), "مستني التسجيل")

    def test_password_needed_without_invite(self):
        r = self.create(invite="")
        self.assertContains(r, "لينك دعوة")
        self.assertFalse(User.objects.filter(username="mona").exists())

    def test_person_picks_password_and_is_signed_in(self):
        self.create()
        path = self.link_path()
        visitor = Client()
        self.assertContains(visitor.get(path), "أهلاً منى")
        r = self.accept(path, visitor)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(visitor.get("/").wsgi_request.user.username, "mona")   # signed in, no login page
        u = User.objects.get(username="mona")
        self.assertTrue(u.check_password(NEW_PASSWORD))
        self.assertFalse(u.profile.awaiting_signup)
        # the link works once only
        self.assertContains(Client().get(path), "مبقاش شغال")
        # and the new password works on the login page
        r = Client().post(reverse("login"), {"username": "mona", "password": NEW_PASSWORD})
        self.assertRedirects(r, "/", fetch_redirect_response=False)

    def test_weak_password_refused(self):
        self.create()
        path = self.link_path()
        r = self.accept(path, password="12345678")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(User.objects.get(username="mona").profile.awaiting_signup)

    def test_cannot_sign_in_before_using_link(self):
        self.create()
        r = Client().post(reverse("login"), {"username": "mona", "password": ""})
        self.assertEqual(r.status_code, 200)   # the login page again, with its error

    def test_wrong_or_tampered_link_refused(self):
        self.create()
        path = self.link_path()
        bad = path.rstrip("/")[:-3] + "abc/"
        self.assertContains(Client().get(bad), "مبقاش شغال")
        self.assertContains(Client().get("/invite/zzz/abc/"), "مبقاش شغال")

    def test_new_link_kills_old_one(self):
        self.create()
        old = self.link_path()
        u = User.objects.get(username="mona")
        r = self.client.post(reverse("user_invite", args=[u.pk]))
        self.assertEqual(r["Location"], reverse("user_share", args=[u.pk]))
        new = self.link_path()
        self.assertNotEqual(old, new)
        self.assertContains(Client().get(old), "مبقاش شغال")
        self.assertContains(Client().get(new), "أهلاً منى")

    def test_stopped_account_link_refused(self):
        self.create()
        path = self.link_path()
        User.objects.filter(username="mona").update(is_active=False)
        self.assertContains(Client().get(path), "مبقاش شغال")

    def test_no_new_link_for_account_that_signed_up(self):
        self.create()
        self.accept(self.link_path())
        u = User.objects.get(username="mona")
        self.client.post(reverse("user_invite", args=[u.pk]))
        u.refresh_from_db()
        self.assertTrue(u.check_password(NEW_PASSWORD))   # password kept, no new link

    def test_temporary_password_replaces_invite(self):
        self.create()
        u = User.objects.get(username="mona")
        self.client.post(reverse("user_edit", args=[u.pk]), {
            "full_name": "منى", "username": "mona", "role": "inspector", "branches": [self.br.pk],
            "is_active": "on", "password": "Kmtw-4827-hpR"})
        p = Profile.objects.get(user=u)
        self.assertFalse(p.awaiting_signup)
        self.assertTrue(p.must_change_password)

    def test_link_cannot_be_made_for_a_stronger_account(self):
        self.create()
        u = User.objects.get(username="mona")
        weak = User.objects.create_user("mgr", password="x")
        Profile.objects.create(user=weak, role="branch_manager", caps=["users.view", "users.edit"])
        weak.profile.branches.set([Branch.objects.create(name="فرع تاني")])
        self.client.force_login(weak)
        self.assertEqual(self.client.post(reverse("user_invite", args=[u.pk])).status_code, 403)

    def test_link_uses_public_address(self):
        self.create()
        u = User.objects.get(username="mona")
        request = self.client.get(reverse("users")).wsgi_request
        with self.settings(PUBLIC_URL="https://quality.example.com/"):
            self.assertTrue(invite_link(request, u).startswith("https://quality.example.com/invite/"))

    def test_message_also_carries_the_apps_own_address(self):
        """The invite link works once; the app's address in the same message is the one to keep."""
        address = "https://quality.example.com/"
        with self.settings(PUBLIC_URL=address):
            page = self.client.get(self.create()["Location"])
        text = page.context["text"]
        self.assertIn(page.context["invite"], text)
        self.assertTrue(text.endswith("\n" + address))   # alone on the last line, so WhatsApp makes it a link
        self.assertIn(quote(text), page.context["wa"])
        self.assertContains(page, "لينك البرنامج</span>")
