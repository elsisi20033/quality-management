"""The «new report» page and the bottom menu on a phone, in a real browser: «الكل ✓» and what covers what.

Skipped when Playwright is not installed (see test_mobile_layout.py).
"""
import os
import unittest

from django.contrib.auth.models import User
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client
from django.urls import reverse

from ..models import Branch
from .helpers import make_item, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

RATED = "() => [...document.querySelectorAll('.seg input:checked')].map(i => i.value)"
# the ratings in the draft kept on the phone (a night visit has a draft of its own). Read from where it is kept, not by
# loading the page again: the tests' in-memory database can lose the sign-in when requests come together.
DRAFT = """async () => {
  const key = document.getElementById('branch').value + '|' + document.getElementById('date').value;
  const draft = await QAOffline.getDraft(key) || await QAOffline.getDraft(key + '|n');
  return draft ? draft.entries.filter(([name]) => name.startsWith('item_')).map(([, value]) => value) : null;
}"""
# the links of «المزيد» that something else covers
COVERED = """() => [...document.querySelectorAll('#navRest a')].filter(a => {
  const r = a.getBoundingClientRect();
  return !a.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2));
}).map(a => a.textContent.trim())"""


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class EntryPhoneTests(StaticLiveServerTestCase):
    def setUp(self):
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"   # as in test_mobile_layout.py
        client = Client()
        client.force_login(User.objects.create_superuser("phone", "", "x"))
        self.branch = Branch.objects.create(name="البستان")
        for n in range(3):
            make_item(f"بند {n}", section="النظافة", order=n)
        pw = sync_playwright().start()
        self.addCleanup(pw.stop)
        browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None)
        self.addCleanup(browser.close)
        context = browser.new_context(viewport={"width": 360, "height": 780}, is_mobile=True, has_touch=True)
        context.add_cookies([{"name": "sessionid", "value": client.cookies["sessionid"].value,
                              "url": self.live_server_url}])
        self.page = context.new_page()

    def open(self, name, query=""):
        self.page.goto(self.live_server_url + reverse(name) + query)

    def test_all_good_keeps_a_marked_problem_and_goes_in_the_draft(self):
        self.open("entry", f"?branch={self.branch.pk}")
        self.page.click("#foldAll")
        self.page.locator(".seg").first.locator("label.r0").click()
        self.page.locator("[data-allgood]").first.click()
        rated = self.page.evaluate(RATED)
        self.assertEqual(sorted(rated), ["0", "2", "2"])
        self.page.wait_for_timeout(1200)   # the draft is kept half a second after the last change
        self.assertEqual(self.page.evaluate(DRAFT), rated)

    def test_all_good_alone_goes_in_the_draft(self):
        self.open("entry", f"?branch={self.branch.pk}")
        self.page.locator("[data-allgood]").first.click()
        self.page.wait_for_timeout(1200)
        self.assertEqual(self.page.evaluate(DRAFT), ["2", "2", "2"])

    def test_the_save_bar_does_not_cover_more(self):
        self.open("entry", f"?branch={self.branch.pk}")
        self.page.tap("#navMore")
        self.assertGreater(self.page.locator("#navRest a").count(), 0)
        self.assertEqual(self.page.evaluate(COVERED), [])

    def test_the_map_stays_under_the_menu(self):
        """The map's own layers (400 and more) would be drawn over the menu if its box didn't hold them in."""
        self.open("entry")
        self.assertEqual(self.page.evaluate("""() => {
          const map = document.createElement('div');
          map.className = 'lm-map';
          document.body.appendChild(map);
          return getComputedStyle(map).isolation;
        }"""), "isolate")

    def test_an_error_stays_and_a_section_opens_with_the_keyboard(self):
        self.open("entry", f"?branch={self.branch.pk}")
        self.page.evaluate("QAToast('ماتحفظش', 'error')")
        self.page.wait_for_timeout(6000)   # an ordinary message is gone by then
        self.assertEqual(self.page.locator(".toast[role=alert]").count(), 1)
        self.page.click(".toast-x")
        self.assertEqual(self.page.locator(".toast[role=alert]").count(), 0)
        name = self.page.locator(".sec-btn").first
        before = name.get_attribute("aria-expanded")
        name.focus()
        self.page.keyboard.press("Enter")
        self.assertNotEqual(name.get_attribute("aria-expanded"), before)

    def test_leaving_settings_with_a_change_asks_first(self):
        asked = []
        self.page.on("dialog", lambda d: (asked.append(d.type), d.accept() if d.type == "beforeunload" else d.dismiss()))
        self.open("general_settings")
        link = self.page.locator(".set-back").first
        self.page.evaluate("""() => { const i = document.querySelector('main form input[type=number]');
            i.value = '11'; i.dispatchEvent(new Event('input', {bubbles: true})); }""")
        link.click()
        self.page.wait_for_timeout(500)
        self.assertEqual(asked, ["confirm"])
        self.assertIn(reverse("general_settings"), self.page.url)
