"""The employees' names on the «new report» page in a real browser, on a phone: marking them rates the item, and the marks
come back with the draft. Skipped when Playwright is not installed (see test_mobile_layout.py)."""
import os
import unittest

from django.contrib.auth.models import User
from django.test import Client
from django.urls import reverse

from ..models import Branch, Evaluation, HrBranch, HrEmployee, HrSettings, ReportType, forget_report_types
from .browser import BrowserTests
from .helpers import make_item, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

RATED = "() => [...document.querySelectorAll('.seg input:checked')].map(i => i.value)"
KEPT = """async () => { const d = await QAOffline.getDraft('papers|' + document.getElementById('branch').value + '|'
  + document.getElementById('date').value); return d ? d.entries.filter(([k]) => k.startsWith('cert_') && k !== 'cert_seen'
  && k !== 'cert_need').length : 0; }"""


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class StaffListTests(BrowserTests):
    def setUp(self):
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"   # as in test_mobile_layout.py
        self.addCleanup(forget_report_types)
        client = Client()
        client.force_login(User.objects.create_superuser("phone", "", "x"))
        ReportType.objects.create(key="papers", name="الأوراق", mode="checklist", period="week", audience="branch")
        forget_report_types()
        branch = Branch.objects.create(name="الجامعة")
        item = make_item("الشهادات الصحية", 1, "المستندات", kind="papers")
        HrSettings.objects.all().delete()
        HrSettings.objects.create(item=item)
        place = HrBranch.objects.create(hr_id=1, name="الجامعة", branch=branch)
        for n, state in enumerate(("works", "works", "absent")):
            HrEmployee.objects.create(hr_id=n + 1, name=f"موظف {n}", title="شيف", hr_branch=place, state=state)
        pw = sync_playwright().start()
        self.addCleanup(pw.stop)
        browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None)
        self.addCleanup(browser.close)
        context = browser.new_context(viewport={"width": 360, "height": 780}, is_mobile=True, has_touch=True)
        context.add_cookies([{"name": "sessionid", "value": client.cookies["sessionid"].value,
                              "url": self.live_server_url}])
        self.page = context.new_page()
        self.url = self.live_server_url + reverse("entry") + f"?report=papers&branch={branch.pk}"
        self.page.goto(self.url)

    def test_marking_rates_the_item_and_the_draft_keeps_it(self):
        page = self.page
        page.click("[data-allgood]")   # «الكل ✓» of the section doesn't answer for the people
        self.assertEqual(page.evaluate(RATED), [])
        page.click('label[for="cert2_0"]')
        self.assertEqual(page.evaluate(RATED), [])   # one is still left
        page.click("[data-staff-all]")   # employee 1 too, whose number is also the value of «موجودة»
        self.assertEqual(page.evaluate(RATED), ["0"])
        self.assertEqual(page.inner_text("[data-staff-have]"), "1")   # the absent one is left as it is
        page.wait_for_timeout(700)   # the draft is written half a second after the last tap
        self.assertEqual(page.evaluate(KEPT), 2)
        page.goto(self.url)
        page.wait_for_selector(".draft-box")
        self.assertEqual((page.evaluate(RATED), page.inner_text("[data-staff-missing]")), (["0"], "1"))
        page.click("[data-toggle]")
        page.click('label[for="cert2_1"]')
        self.assertEqual(page.evaluate(RATED), ["1"])
        page.click('.dock button[type="submit"]')
        page.wait_for_url("**/evaluations/**")
        line = Evaluation.objects.get().lines.get()
        self.assertEqual((line.problem, line.health_checks.filter(there=True).count(), line.health_checks.count()),
                         (False, 2, 3))
