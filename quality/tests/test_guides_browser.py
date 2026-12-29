"""The player of the explainer videos (guides.js) in a real browser: it asks for the video only after the tap, tells the
server where the person stopped, goes on from there, and takes the card away. Skipped without Playwright."""
import os
import unittest

from django.contrib.auth.models import User
from django.test import Client, override_settings
from django.urls import reverse

from ..models import GuideView
from ..permissions import landing
from .browser import BrowserTests
from .helpers import TMP_MEDIA, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)
from .test_guides import make_guide

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

# the test's file has a length but no pictures: say by hand where the player is
STOP_AT = """at => {
  const video = document.querySelector('#guideDlg video');
  Object.defineProperty(video, 'currentTime', {value: at, configurable: true, writable: true});
  video.dispatchEvent(new Event('pause'));
}"""


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
@override_settings(MEDIA_ROOT=TMP_MEDIA)
class PlayerTests(BrowserTests):
    def setUp(self):
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"   # as in test_mobile_layout.py
        user = User.objects.create_superuser("phone", "", "x")
        self.video = make_guide(jobs=["admin"])
        self.first_page = self.live_server_url + reverse(landing(user))
        client = Client()
        client.force_login(user)
        playwright = sync_playwright().start()
        self.addCleanup(playwright.stop)
        browser = playwright.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None)
        self.addCleanup(browser.close)
        context = browser.new_context(viewport={"width": 320, "height": 640}, service_workers="block")
        context.add_cookies([{"name": "sessionid", "value": client.cookies["sessionid"].value, "url": self.live_server_url}])
        self.page = context.new_page()
        self.asked = []
        self.page.on("request", lambda r: self.asked.append(r.url))
        self.page.goto(self.first_page)

    def stop_at(self, second):
        with self.page.expect_response(lambda r: "/seen/" in r.url):
            self.page.evaluate(STOP_AT, second)

    def view(self):
        with self.between_answers():
            return GuideView.objects.get()

    def test_watching_from_the_card(self):
        address = self.live_server_url + self.video.file.url
        self.assertNotIn(address, self.asked)
        self.page.click("#guideCard .btn")
        self.assertTrue(self.page.locator("#guideDlg").is_visible())
        self.page.wait_for_timeout(200)
        self.assertIn(address, self.asked)
        self.stop_at(40)
        self.assertEqual(self.view().at, 40)
        self.assertEqual(self.page.get_attribute("#guideCard .guide-poster", "data-at"), "40")
        self.stop_at(95)
        self.page.wait_for_selector("#guideCard", state="detached")
        self.assertIsNotNone(self.view().done_at)
        self.page.click("[data-guide-close]")
        self.page.wait_for_selector("#guideDlg video:not([src])", state="attached")   # closing says so a moment later
        self.assertFalse(self.page.locator("#guideDlg").is_visible())

    def test_closing_the_card(self):
        with self.page.expect_response(lambda r: "/hide/" in r.url):
            self.page.click("[data-guide-hide]")
        self.assertEqual(self.page.locator("#guideCard").count(), 0)
        self.assertIsNotNone(self.view().hidden_at)
        self.page.goto(self.first_page)
        self.assertEqual(self.page.locator("#guideCard").count(), 0)
