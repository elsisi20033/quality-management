"""«البرنامج يتحدّث لوحده» as the person sees it, in a real browser: what is new waits behind a button, then takes its place
without touching the rows that were there; and a page asked for before the tap. Skipped without Playwright."""
import datetime
import os
import unittest

from django.contrib.auth.models import User
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from ..models import (ApprovalPolicy, Branch, Evaluation, EvaluationLine, GeneralSettings, Notification, Profile, Role,
                      SecuritySettings)
from ..permissions import forget_roles
from .helpers import make_item, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:
    sync_playwright = None

ROWS = "[data-fresh^=approvals] > [data-fresh-id]"


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class OpenPageTests(StaticLiveServerTestCase):
    workers = "block"

    def setUp(self):
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"   # as in test_mobile_layout.py
        SecuritySettings.objects.all().delete()
        SecuritySettings.objects.create(single_session=False, alert_new_device=False, bot_guard=False)
        ApprovalPolicy.objects.all().delete()
        s = GeneralSettings.get()
        s.offline_visits = 0   # nothing else asks for pages in the background
        s.save()
        # someone who only approves: their phone has no empty forms to keep, so nothing but the test asks for pages
        Role.objects.create(code="approver", name="معتمد", caps=["view_all", "approvals.view", "report.quality.view",
                                                                "report.quality.approve"])
        forget_roles()
        self.addCleanup(forget_roles)
        self.boss = User.objects.create_user("phone", password="x")
        Profile.objects.create(user=self.boss, role="approver")
        self.branches = [Branch.objects.create(name=n) for n in ("الحدائق", "الشاطئ", "النخيل")]
        self.item = make_item("نظافة الثلاجة", section="النظافة")
        client = Client()
        client.force_login(self.boss)
        playwright = sync_playwright().start()
        self.addCleanup(playwright.stop)
        browser = playwright.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None)
        self.addCleanup(browser.close)
        context = browser.new_context(viewport={"width": 320, "height": 640}, is_mobile=True, has_touch=True,
                                      service_workers=self.workers)
        context.add_cookies([{"name": "sessionid", "value": client.cookies["sessionid"].value,
                              "url": self.live_server_url}])
        self.page = context.new_page()
        self.page.set_default_timeout(8000)
        expect.set_options(timeout=8000)

    def waiting(self, branch, days=1):
        """A report of this branch, sent and waiting for approval."""
        now = timezone.now()
        e = Evaluation.objects.create(branch=self.branches[branch], date=timezone.localdate() - datetime.timedelta(days),
                                      status="pending", created_by=self.boss, stage_at=now,
                                      deadline=now + datetime.timedelta(hours=20 - branch))
        EvaluationLine.objects.create(evaluation=e, item=self.item, item_name=self.item.name, section="النظافة",
                                      max_score=2, rating=0, problem=True)
        return e

    def open(self, name):
        self.page.goto(self.live_server_url + reverse(name))


class NewRowsTests(OpenPageTests):
    def names(self):
        return [b.split(" ")[0] for b in self.page.locator(f"{ROWS} [data-fresh-mark]").all_inner_texts()]

    def test_new_reports_wait_behind_a_button(self):
        self.waiting(0)
        self.open("approvals")
        self.assertEqual(self.names(), ["الحدائق"])
        self.page.evaluate("window.first = document.querySelector('[data-fresh^=approvals] > [data-fresh-id]')")
        self.waiting(1)
        gone = self.waiting(2)
        Notification.objects.create(user=self.boss, text="وصل تقرير")
        self.page.evaluate("QALive.beat()")
        pill = self.page.locator(".fresh-pill")
        expect(pill).to_have_text("وصل 2 جداد، اعرضهم")
        expect(self.page.locator(".bell b")).to_have_count(1)   # the search beside it looks like it, without a number
        expect(self.page.locator("[data-bell] b")).to_have_text("1")
        self.assertEqual(self.names(), ["الحدائق"])   # nothing moved
        box = pill.bounding_box()
        self.assertTrue(box["x"] >= 0 and box["x"] + box["width"] <= 320 and box["height"] >= 44, box)
        pill.tap()
        expect(pill).to_be_hidden()
        self.assertEqual(self.names(), ["النخيل", "الشاطئ", "الحدائق"])   # each in its place: the soonest due first
        self.assertEqual(self.page.locator(".fresh-word").count(), 2)
        self.assertTrue(self.page.evaluate("window.first.isConnected"))   # the row that was there wasn't touched
        self.assertEqual(self.page.locator("[data-fresh-copy=count]").inner_text(), "3")
        # one of the new ones is approved from the list as usual
        self.page.locator("[data-ask]").first.tap()
        expect(self.page.locator(".q-ok.asking .ok-form button")).to_be_visible()
        # somebody else took care of one: nothing new, but the list isn't right any more
        Evaluation.objects.filter(pk=gone.pk).update(status="closed")
        self.page.evaluate("QALive.beat()")
        expect(pill).to_have_text("القايمة اتغيّرت، حدّثها")
        pill.tap()
        expect(self.page.locator(ROWS)).to_have_count(2)

    def test_the_first_notification_of_an_empty_page(self):
        self.open("notifications")
        self.assertTrue(self.page.locator("#notifEmpty").is_visible())
        Notification.objects.create(user=self.boss, text="تنبيه جديد خالص")
        self.page.evaluate("QALive.beat()")
        pill = self.page.locator(".fresh-pill")
        expect(pill).to_have_text("وصل واحد جديد، اعرضه")
        pill.tap()
        expect(self.page.locator("#notifList")).to_contain_text("تنبيه جديد خالص")
        self.assertFalse(self.page.locator("#notifEmpty").is_visible())
        self.page.locator("[data-act=delete]").evaluate("button => button.click()")   # and its buttons work
        expect(self.page.locator("#notifEmpty")).to_be_visible()
        expect(self.page.locator(".bell b")).to_have_count(0)


class PageAheadTests(OpenPageTests):
    workers = "allow"

    def was_ahead(self):
        return self.page.evaluate("document.body.dataset.ahead || ''")

    def test_the_first_report_is_ready_before_the_tap(self):
        first = self.waiting(0)
        self.open("approvals")
        self.page.evaluate("navigator.serviceWorker.ready.then(() => 1)")
        asked = lambda r: r.url.endswith(reverse("detail", args=[first.pk]))   # noqa: E731
        with self.page.context.expect_event("response", asked):   # by the service worker, before any tap
            self.page.reload()
        self.page.wait_for_timeout(300)
        self.page.locator(f"{ROWS} a.q-row").first.tap()
        self.page.wait_for_url("**" + reverse("detail", args=[first.pk]))
        self.assertEqual(self.was_ahead(), "1")
        self.page.reload()                    # a refresh asks the server again
        self.assertEqual(self.was_ahead(), "")
