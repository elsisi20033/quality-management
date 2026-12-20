"""«من جهات الاتصال»: picking a user's phone number from the phone's contacts on the user form (contact-pick.js).

The browser part needs Playwright (skipped without it, like test_mobile_layout.py). The phone's contacts are
faked in the page, since a test browser has none.
"""
import os
import unittest

from django.contrib.auth.models import User
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client
from django.urls import reverse

from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # not installed: the browser test is skipped
    sync_playwright = None

# A phone that can open its contacts: navigator.contacts.select() answers with this contact.
FAKE_CONTACTS = """
window.ContactsManager = function () {};
Object.defineProperty(navigator, 'contacts', {value: {
  select: async () => [{name: ['أحمد'], tel: ['+20 101 234 5678', '0223456789']}],
}});
"""


class ContactPickPageTests(LoggedIn):
    def test_phone_box_asks_for_the_contacts_button(self):
        page = self.client.get(reverse("user_new")).content.decode()
        self.assertIn("data-contact-pick", page)
        self.assertIn("contact-pick.js", page)


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class ContactPickBrowserTests(StaticLiveServerTestCase):
    def setUp(self):
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"   # Playwright runs its own event loop
        User.objects.create_superuser("boss", "", "x")
        client = Client()
        client.force_login(User.objects.get(username="boss"))
        self.session = client.cookies["sessionid"].value

    def open_form(self, pw, fake_contacts):
        browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None)
        context = browser.new_context()
        context.add_cookies([{"name": "sessionid", "value": self.session, "url": self.live_server_url}])
        if fake_contacts:
            context.add_init_script(FAKE_CONTACTS)
        page = context.new_page()
        page.goto(self.live_server_url + reverse("user_new"))
        return browser, page

    def test_picked_number_goes_in_the_box_as_01(self):
        with sync_playwright() as pw:
            browser, page = self.open_form(pw, fake_contacts=True)
            page.click("text=من جهات الاتصال")
            page.wait_for_function("document.getElementById('id_phone').value !== ''")
            self.assertEqual(page.input_value("#id_phone"), "01012345678")
            browser.close()

    def test_no_button_where_the_phone_cannot_open_contacts(self):
        with sync_playwright() as pw:
            browser, page = self.open_form(pw, fake_contacts=False)
            self.assertEqual(page.locator(".contact-pick").count(), 0)
            browser.close()
