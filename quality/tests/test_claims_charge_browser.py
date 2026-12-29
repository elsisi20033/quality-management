"""«حدد البند، ويتحمّل على مين» in a real browser (claims-charge.js): the suggested items, the list with its search and
tabs, more than one item, and that nothing is wider than a small phone. Skipped without Playwright."""
import os
import unittest

from django.contrib.auth.models import User
from django.test import Client
from django.urls import reverse

from ..models import Branch, Claim, ClaimSettings, Department, Item
from .browser import BrowserTests
from .helpers import make_item, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

LONG = "هل يتم الالتزام بنظافة أرفف الثلاجات و استاندات العرض و جوانات الثلاجات و غطاء مروحة التبريد ؟"
WIDER = "() => document.documentElement.scrollWidth > innerWidth || (d => d.scrollWidth > d.clientWidth)(document.getElementById('chargeList'))"


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class ChargeBrowserTests(BrowserTests):
    def setUp(self):
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"   # as in test_mobile_layout.py
        boss = User.objects.create_superuser("boss", "", "x")
        branch = Branch.objects.create(name="البستان")
        repair = Department.objects.create(name="الصيانة")
        self.buying = Department.objects.create(name="المشتريات")
        Item.objects.all().delete()
        self.clean = make_item(LONG, "6", "أعمال النظافة", 1)
        self.drains = make_item("هل بالوعات الصرف محكمة الغلق ؟", "9", "الصيانات", 2)
        self.basins = make_item("هل أحواض غسيل الأيدي تعمل بكفاءة ؟", "9", "الصيانات", 3)
        Item.objects.filter(pk__in=[self.drains.pk, self.basins.pk]).update(kind="maintenance")
        ClaimSettings.objects.update_or_create(pk=ClaimSettings.get().pk, defaults={
            "department": repair, "kinds": ["quality", "maintenance"]})
        self.claim = Claim.objects.create(branch=branch, equipment="تلاجة النار", problem="الأرفف اتقطعت", opened_by=boss)
        client = Client()
        client.force_login(boss)
        playwright = sync_playwright().start()
        self.addCleanup(playwright.stop)
        browser = playwright.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None)
        self.addCleanup(browser.close)
        context = browser.new_context(viewport={"width": 320, "height": 640}, service_workers="block")
        context.add_cookies([{"name": "sessionid", "value": client.cookies["sessionid"].value, "url": self.live_server_url}])
        self.page = context.new_page()
        self.wrong = []
        self.page.on("pageerror", lambda e: self.wrong.append(str(e)))
        self.page.goto(self.live_server_url + reverse("claim_detail", args=[self.claim.pk]))

    def picks(self):
        return self.page.locator("[data-picks] .on").count()

    def row(self, item):
        return self.page.locator(f'#chargeList [data-item="{item.pk}"]')

    def find(self, text):
        self.page.fill("[data-find]", text)

    def test_from_the_suggestion_to_saving_two_items(self):
        page = self.page
        page.click(f'[data-pick="{self.clean.pk}"]')   # suggested: «تلاجة» is in it, and it shows in full
        self.assertIn("غطاء مروحة التبريد", page.inner_text("[data-picks]"))
        page.click("[data-open-list]")
        page.click('[data-tab="maintenance"]')
        self.find("بلاعة")
        self.assertTrue(self.row(self.drains).is_visible())
        self.assertFalse(self.row(self.basins).is_visible())
        self.find("حوض")
        self.assertTrue(self.row(self.basins).is_visible())
        self.row(self.basins).click()
        self.assertFalse(page.evaluate(WIDER))
        self.assertIn("بندين", page.inner_text("[data-done]"))
        page.click("[data-done]")
        self.assertEqual(self.picks(), 2)
        page.click(".chg-rest summary")
        page.click("label:has-text('المشتريات')")
        self.assertIn("هيتحوّل من الصيانة للمشتريات", page.inner_text("[data-says]"))
        self.assertFalse(page.evaluate(WIDER))
        with page.expect_navigation():
            page.click("#chargeForm button:has-text('حفظ')")
        with self.between_answers():
            claim = Claim.objects.get()
            self.assertEqual((set(claim.items), claim.charge_dept), ({self.clean, self.basins}, self.buying))
        self.assertEqual(self.wrong, [])

    def test_no_item_goes_away_when_one_is_chosen_and_something_must_be(self):
        page = self.page
        page.click(".chg-two label:last-child")
        page.click("#chargeForm button:has-text('حفظ')")
        self.assertTrue(page.is_visible("[data-no-item]"))
        page.click('[data-pick="none"]')
        self.assertFalse(page.is_visible("[data-no-item]"))
        page.click(f'[data-pick="{self.clean.pk}"]')
        self.assertEqual(self.picks(), 1)
        page.click(f'[data-pick="{self.clean.pk}"]')
        self.assertEqual(self.picks(), 0)

    def test_a_search_that_is_only_in_the_other_report(self):
        page = self.page
        page.click("[data-open-list]")
        self.find("مروحة")   # the list opened on maintenance
        page.click("[data-elsewhere]")
        self.assertTrue(self.row(self.clean).is_visible())
        self.assertEqual(self.row(self.clean).locator("mark").count(), 1)
        self.find("زرافة")
        self.assertTrue(page.is_visible("[data-empty]"))
        self.assertEqual(self.wrong, [])
