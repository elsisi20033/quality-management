"""A form sent with an old CSRF token (quality/csrf_failure.py): a double tap on «دخول», or a page left open."""
from django.test import Client, TestCase
from django.urls import reverse

from .helpers import make_user, setUpModule, tearDownModule  # noqa: F401


class OldTokenTests(TestCase):
    def setUp(self):
        make_user("sara", "quality_manager", "right-pass-1")
        self.web = Client(enforce_csrf_checks=True)
        self.login = reverse("login")

    def send(self, token, **more):
        return self.web.post(self.login, {"username": "sara", "password": "right-pass-1",
                                          "csrfmiddlewaretoken": token, **more})

    def test_second_tap_on_sign_in_goes_on_to_the_app(self):
        self.web.get(self.login)
        token = self.web.cookies["csrftoken"].value
        self.assertRedirects(self.send(token), "/", fetch_redirect_response=False)
        again = self.send(token, next="/notifications/")   # the token changed when the first one signed in
        self.assertIn("expired=1", again.url)
        self.assertRedirects(self.web.get(again.url), "/notifications/", fetch_redirect_response=False)

    def test_old_sign_in_page_opens_fresh_and_signs_nobody_in(self):
        page = self.web.get(self.send("x" * 32).url)
        self.assertContains(page, "الصفحة كانت قديمة")
        self.assertNotIn("_auth_user_id", self.web.session)

    def test_next_never_leaves_the_app(self):
        self.web.get(self.login)
        token = self.web.cookies["csrftoken"].value
        self.send(token)
        again = self.send(token, next="https://evil.example/")
        self.assertRedirects(self.web.get(again.url), "/", fetch_redirect_response=False)

    def test_other_pages_are_still_refused_with_a_clear_text(self):
        self.web.force_login(make_user("omar", "quality_manager"))
        page = self.web.post(reverse("logout"))
        self.assertContains(page, "ارجع للصفحة وحدّثها", status_code=403)
        self.assertIn("_auth_user_id", self.web.session)
