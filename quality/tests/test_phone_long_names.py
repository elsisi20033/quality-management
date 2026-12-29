"""Long names on a phone: nothing of them may be cut off. The names of products and suppliers on «الموردين والاستلام» in
the settings, and a report's own long name in the menu at the bottom. (Every page's width: test_mobile_layout.py.)"""
import os
import unittest

from django.contrib.auth.models import User
from django.test import Client
from django.urls import reverse

from ..models import Product, ReportType, SecuritySettings, Supplier
from .browser import BrowserTests
from .helpers import make_user, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # not installed: the tests are skipped
    sync_playwright = None

WIDTHS = (320, 360, 393, 430)

# the name boxes that are off the screen, or too narrow for the name written in them
CUT_NAMES = """() => [...document.querySelectorAll('.sup-tbl input[name=name]')].filter(box => {
    const r = box.getBoundingClientRect();
    return r.left < 0 || r.right > innerWidth || box.scrollWidth > box.clientWidth;
}).map(box => box.value)"""

# the links of the bottom menu that are off the screen, or with a label wider than their own box
CUT_LINKS = """() => [...document.querySelectorAll('.topbar .nav > a')].filter(a => {
    const r = a.getBoundingClientRect();
    return r.left < 0 || r.right > innerWidth || a.scrollWidth > a.clientWidth + 1;
}).map(a => a.textContent.trim())"""


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class LongNamesOnAPhoneTests(BrowserTests):
    def setUp(self):
        # Playwright runs its own event loop; Django's database calls are safe here (one thread per test)
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
        # the database is emptied after each browser test, and with it the module's security settings
        SecuritySettings.objects.all().delete()
        SecuritySettings.objects.create(single_session=False, alert_new_device=False, bot_guard=False)

    def cut_off(self, user, path, find):
        """What `find` finds on the page at each phone width: {width: [names]}, only the widths with something cut."""
        client = Client()
        client.force_login(user)
        found = {}
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None)
            context = browser.new_context(viewport={"width": WIDTHS[0], "height": 740}, is_mobile=True, has_touch=True)
            context.add_cookies([{"name": "sessionid", "value": client.cookies["sessionid"].value,
                                  "url": self.live_server_url}])
            page = context.new_page()
            for width in WIDTHS:
                page.set_viewport_size({"width": width, "height": 740})
                page.goto(self.live_server_url + path)
                self.assertGreater(page.locator(".topbar .nav > a").count(), 1)   # the page itself, not the login page
                names = page.evaluate(find)
                if names:
                    found[width] = names
            browser.close()
        return found

    def test_product_and_supplier_names_show_whole(self):
        admin = User.objects.create_superuser("boss", "", "x")
        Product.objects.create(name="جبنة موتزاريلا مبشورة للبيتزا", unit="كيلو")
        Supplier.objects.create(name="شركة مزارع الوادي للخضروات", contact="محمود عبد الرحمن", phone="01000000055")
        for tab in ("products", "suppliers", "reasons", "accept"):
            self.assertEqual(self.cut_off(admin, reverse("supplier_data") + f"?tab={tab}", CUT_NAMES), {}, tab)

    def test_a_long_report_name_keeps_settings_in_the_menu(self):
        """The legal affairs officer: «+» is named after their one report, which is long."""
        ReportType.objects.create(key="r90", name="أسبوعي الشؤون القانونية", mode="checklist", period="week")
        officer = make_user("officer", "legal_officer", caps=[
            "report.r90.view", "report.r90.edit", "legal.view", "legal.edit", "legal_data.edit"])
        self.assertEqual(self.cut_off(officer, reverse("help"), CUT_LINKS), {})
