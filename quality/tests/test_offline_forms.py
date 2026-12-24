"""Filling in any report with no connection, in a real browser: the reports that come with the app and one added in the
settings (sw.js, offline.js, entry-save.js). Skipped without Playwright, like test_mobile_layout.py."""
import os
import unittest

from django.contrib.auth.models import User
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from .. import general
from ..models import Branch, Evaluation, GeneralSettings, Item, ItemScope, ReportType
from ..models.reports import BUILTIN_REPORTS
from .helpers import setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:
    sync_playwright = None

REPORTS = ("quality", "maintenance", "visit", "r77")
KEPT = """async () => {
  const name = (await caches.keys()).find((k) => k.startsWith('qa-forms-'));
  return name ? (await (await caches.open(name)).keys()).length : 0;
}"""
FORGET_ONE = """async (part) => {
  const cache = await caches.open((await caches.keys()).find((k) => k.startsWith('qa-forms-')));
  const key = (await cache.keys()).find((r) => r.url.endsWith(part));
  return cache.delete(key);
}"""


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class OfflineFormsTests(StaticLiveServerTestCase):
    def setUp(self):
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"   # as in test_verify_offline.py
        self.branch = Branch.objects.create(name="البستان", type="sales")
        for key, spec in BUILTIN_REPORTS.items():   # a browser test may start from an emptied database
            ReportType.objects.get_or_create(key=key, defaults={"builtin": True, **spec})
        ReportType.objects.create(key="r77", name="فتح الفرع", mode="checklist", order=9)
        for kind in REPORTS:
            item = Item.objects.create(name=f"بند {kind}", section="عام", kind=kind)
            ItemScope.objects.create(item=item, location_type="sales", max_score=1)
        client = Client()
        client.force_login(User.objects.create_superuser("phone", "", "x"))
        # only the forms are kept, not visits too: the test server answers over one SQLite connection, where requests at
        # the same moment can lose the sign-in (as in test_offline_visits.py)
        self.addCleanup(general.forget)
        GeneralSettings.objects.update_or_create(pk=GeneralSettings.get().pk, defaults={"offline_visits": 0})
        general.forget()
        pw = sync_playwright().start()
        self.addCleanup(pw.stop)
        browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None)
        self.addCleanup(browser.close)
        self.browser = browser
        self.cookie = {"name": "sessionid", "value": client.cookies["sessionid"].value, "url": self.live_server_url}

    def new_page(self, **options):
        self.context = self.browser.new_context(viewport={"width": 360, "height": 780}, **options)
        self.context.add_cookies([self.cookie])
        self.page = self.context.new_page()
        return self.page

    def wait_kept(self, count):
        """The next pages go on with what is missing (the sign-in may have been lost meanwhile, see setUp)."""
        for _ in range(8):
            for _ in range(30):
                if self.page.evaluate(KEPT) == count:
                    return
                self.page.wait_for_timeout(100)
            self.context.add_cookies([self.cookie])
            self.page.goto(self.live_server_url + reverse("notifications"), wait_until="networkidle")
        self.fail(f"{self.page.evaluate(KEPT)} forms kept, not {count}")

    def open(self, query):
        self.page.goto(self.live_server_url + reverse("entry") + query)

    def test_every_report_opens_and_is_saved_with_no_connection(self):
        page = self.new_page()
        page.goto(self.live_server_url + reverse("notifications"), wait_until="networkidle")
        self.wait_kept(len(REPORTS) * 2 + 1)   # each report's empty form and the branch's, and the complaint form

        # a copy that is missing comes back at the next page, though the others are new
        self.assertTrue(page.evaluate(FORGET_ONE, "report=r77"))
        page.reload(wait_until="networkidle")
        self.wait_kept(len(REPORTS) * 2 + 1)

        self.context.set_offline(True)
        for kind in REPORTS:
            for query in (f"?report={kind}&branch={self.branch.pk}", f"?report={kind}"):
                self.open(query)
                expect(page.locator("#f")).to_have_attribute("data-report", kind)
        # a report that isn't kept doesn't open as another one
        self.open(f"?report=r99&branch={self.branch.pk}")
        self.assertEqual(page.locator("#f").count(), 0)

        # what is written in one report stays out of the other of the same branch and day
        self.open(f"?report=r77&branch={self.branch.pk}")
        page.locator("[data-allgood]").first.click()
        page.wait_for_timeout(1200)   # the draft is kept half a second after the last change
        self.open(f"?branch={self.branch.pk}")
        page.wait_for_timeout(500)
        self.assertEqual(page.locator(".draft-box").count(), 0)
        self.open(f"?report=r77&branch={self.branch.pk}")
        expect(page.locator(".draft-box")).to_be_visible()
        page.click("button[form=f]")
        expect(page.locator(".queued")).to_be_visible(timeout=20000)
        self.assertFalse(Evaluation.objects.exists())

        self.context.set_offline(False)
        expect(page.locator("#syncBar")).to_be_hidden(timeout=20000)
        saved = Evaluation.objects.get()
        self.assertEqual((saved.kind, saved.branch, saved.date), ("r77", self.branch, timezone.localdate()))

    def test_a_draft_from_before_goes_to_its_own_report(self):
        """Before, the draft of an added report was kept in the place of the quality visit's."""
        page, item = self.new_page(service_workers="block"), Item.objects.get(kind="r77")
        self.open(f"?report=r77&branch={self.branch.pk}")
        plain = f"{self.branch.pk}|{page.input_value('#date')}"
        page.evaluate("""([key, item]) => QAOffline.saveDraft(key, { entries: [['report', 'r77'], [item, '1']] })""",
                      [plain, f"item_{item.pk}"])
        self.open(f"?branch={self.branch.pk}&night=0")
        page.wait_for_timeout(500)
        self.assertEqual(page.locator(".draft-box").count(), 0)
        self.open(f"?report=r77&branch={self.branch.pk}")
        expect(page.locator(".draft-box")).to_be_visible()
        self.assertTrue(page.is_checked(f"input[name=item_{item.pk}][value='1']"))
        self.assertIsNone(page.evaluate("(key) => QAOffline.getDraft(key).then((d) => d || null)", plain))
