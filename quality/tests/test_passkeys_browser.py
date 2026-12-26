"""«الدخول بالبصمة أو الوش» in a real browser with a pretend fingerprint reader (passkeys.js): adding this device from
«حسابي», signing in with a tap, and what the pages say when it can't be done. What the server accepts and refuses is in
test_passkeys.py. Skipped without Playwright."""
import os
import unittest

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.core.cache import cache
from django.test import Client
from django.urls import reverse

from ..models import Passkey, SecuritySettings
from .helpers import make_user, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)
from .test_mobile_layout import FIND_WIDE

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:
    sync_playwright = None

PASSWORD = "right-pass-1"


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class PasskeyBrowserTests(StaticLiveServerTestCase):
    def setUp(self):
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"   # as in test_mobile_layout.py
        cache.clear()
        self.user = make_user("sara", "branch_manager", PASSWORD)
        playwright = sync_playwright().start()
        self.addCleanup(playwright.stop)
        browser = playwright.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None)
        self.addCleanup(browser.close)
        self.phone = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
                                         service_workers="block")
        self.page = self.phone.new_page()
        self.page.on("dialog", lambda question: question.accept())
        self.reader = self.phone.new_cdp_session(self.page)
        self.reader.send("WebAuthn.enable")
        self.button = self.page.get_by_role("button", name="دخول بالبصمة أو الوش")
        self.hint = self.page.locator("[data-passkey-hint]")
        self.error = self.page.locator("[data-error]")

    def give_a_finger(self):
        """The phone gets a fingerprint reader, with the right finger always on it."""
        self.reader.send("WebAuthn.addVirtualAuthenticator", {"options": {
            "protocol": "ctap2", "transport": "internal", "hasResidentKey": True, "hasUserVerification": True,
            "isUserVerified": True, "automaticPresenceSimulation": True}})

    def goto(self, name):
        self.page.goto(self.live_server_url + reverse(name))

    def session(self):
        """Signed in with the password a moment ago."""
        client = Client()
        client.force_login(self.user)
        self.phone.add_cookies([{"name": "sessionid", "value": client.cookies["sessionid"].value,
                                 "url": self.live_server_url}])
        return client.session

    def add_this_phone(self):
        self.session()
        self.goto("passkeys")
        self.page.get_by_role("button", name="ضيف بصمة الجهاز ده").click()
        expect(self.page.locator(".toast")).to_contain_text("الجهاز اتضاف")

    def test_from_the_password_to_a_tap(self):
        self.give_a_finger()
        self.goto("login")
        expect(self.hint).to_contain_text("أول مرة بس")
        self.page.fill("#id_username", "sara")
        self.page.fill("#id_password", PASSWORD)
        self.page.get_by_role("button", name="دخول", exact=True).click()
        self.page.click("#accountMenu summary")
        self.page.click('.me-rows a[href="/passkeys/"]')
        self.page.get_by_role("button", name="ضيف بصمة الجهاز ده").click()
        row = self.page.locator(".fin-row")
        expect(row).to_contain_text("الجهاز ده")
        expect(row.locator("[data-here]")).to_be_visible()
        expect(self.page.locator("[data-add]")).to_be_hidden()   # this phone has one already

        self.phone.clear_cookies()
        self.page.goto(self.live_server_url + reverse("login") + "?next=/help/")
        expect(self.hint).to_be_hidden()
        self.button.click()
        self.page.wait_for_url(self.live_server_url + reverse("help"))
        self.assertIsNotNone(Passkey.objects.get().last_used_at)

    def test_a_phone_with_no_finger_set_up(self):
        """Only the password is there, as before; and the person's page says what to do."""
        self.goto("login")
        expect(self.button).to_be_hidden()
        expect(self.hint).to_be_hidden()
        self.assertNotIn("ghost", self.page.locator("[data-enter]").get_attribute("class"))
        self.session()
        self.goto("passkeys")
        expect(self.page.locator("[data-say=lock]")).to_be_visible()
        expect(self.page.locator("[data-add]")).to_be_hidden()

    def test_a_tap_before_adding_the_phone_says_how(self):
        self.give_a_finger()
        self.goto("login")
        self.button.click()
        expect(self.error).to_contain_text("لو لسه ماضفتش بصمة الجهاز ده")
        self.assertNotIn("busy", self.button.get_attribute("class"))   # and it can be tapped again
        self.page.set_viewport_size({"width": 320, "height": 640})
        self.assertEqual(self.page.evaluate(FIND_WIDE), [])   # all of it fits the narrowest phone

    def test_a_phone_removed_from_the_account(self):
        self.give_a_finger()
        self.add_this_phone()
        Passkey.objects.all().delete()   # from another device, or with a new password
        self.phone.clear_cookies()
        self.goto("login")
        self.button.click()
        expect(self.error).to_contain_text("الجهاز ده مبقاش متضاف")
        self.goto("login")
        expect(self.hint).to_be_visible()   # like the first time

    def test_removing_it_from_the_page(self):
        self.give_a_finger()
        self.add_this_phone()
        self.page.get_by_role("button", name="شيله").click()
        expect(self.page.locator(".toast")).to_contain_text("مش هيدخل بالبصمة تاني")
        self.assertFalse(Passkey.objects.exists())
        self.assertEqual(self.page.evaluate("localStorage.getItem('qa-passkeys')"), "[]")
        expect(self.page.locator("[data-add]")).to_be_visible()   # it can be added again

    def test_the_password_is_asked_for_when_it_is_time(self):
        """The page was opened just after signing in, and the button tapped much later."""
        self.give_a_finger()
        self.session()
        self.goto("passkeys")
        s = SecuritySettings.get()
        s.passkey_fresh_min = 0
        s.save()
        field = self.page.locator("#finPassword")
        expect(field).to_be_hidden()
        add = self.page.get_by_role("button", name="ضيف بصمة الجهاز ده")
        add.click()
        expect(self.error).to_contain_text("اكتب كلمة السر")
        expect(field).to_be_focused()
        field.fill("wrong")
        field.press("Enter")
        expect(self.error).to_contain_text("كلمة السر غلط")
        field.fill(PASSWORD)
        add.click()
        expect(self.page.locator(".toast")).to_contain_text("الجهاز اتضاف")
        self.assertEqual(Passkey.objects.get().user, self.user)
