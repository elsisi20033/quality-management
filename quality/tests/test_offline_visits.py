"""Opening a visit's page with no connection (offline_visits.py, sw-visits.js, offline-visits.js): which visits the
phone keeps, what a copy leaves out, and the whole thing in a real browser (skipped without Playwright)."""
import datetime
import os
import unittest

from django.contrib.auth.models import User
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from .. import general
from ..models import Branch, CorrectiveAction, Evaluation, EvaluationLine, GeneralSettings, Profile
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:
    sync_playwright = None

COPY = {"HTTP_X_OFFLINE_COPY": "1"}   # how the service worker asks for a page to keep


def set_general(**values):
    s = GeneralSettings.get()
    for name, value in values.items():
        setattr(s, name, value)
    s.save()


class VisitsToKeepTests(LoggedIn):
    def setUp(self):
        self.addCleanup(general.forget)
        self.today = timezone.localdate()
        self.near, self.far = Branch.objects.create(name="القريب"), Branch.objects.create(name="البعيد")
        self.user = User.objects.create_user("insp", password="x")
        Profile.objects.create(user=self.user, role="inspector").branches.set([self.near])

    def visit(self, days_ago, branch=None, **extra):
        return Evaluation.objects.create(branch=branch or self.near, status="closed",
                                         date=self.today - datetime.timedelta(days=days_ago), **extra)

    def kept(self, **params):
        r = self.client.get(reverse("offline_visits"), params)
        return [v["id"] for v in r.json()["visits"]]

    def test_opened_then_own_then_newest_up_to_the_setting(self):
        newest, second, own, opened = (self.visit(1), self.visit(2), self.visit(30, created_by=self.admin_user),
                                       self.visit(40))
        set_general(offline_visits=3)
        self.assertEqual(self.kept(opened=opened.pk), [opened.pk, own.pk, newest.pk])
        set_general(offline_visits=4)
        self.assertEqual(self.kept(opened=opened.pk), [opened.pk, own.pk, newest.pk, second.pk])
        set_general(offline_visits=0)
        self.assertEqual(self.kept(), [])

    def test_only_visits_the_person_may_open(self):
        mine, other = self.visit(1), self.visit(1, self.far)
        deleted = self.visit(3, deleted_at=timezone.now())
        self.client.force_login(self.user)
        self.assertEqual(self.kept(opened=f"{other.pk},{deleted.pk},x,"), [mine.pk])

    def test_the_settings_reach_the_pages(self):
        set_general(offline_visits=7, offline_hours=9)
        self.assertContains(self.client.get(reverse("list")), 'data-keep-visits="7" data-keep-hours="9"')
        self.assertContains(self.client.get(reverse("general_settings") + "?s=offline"), "عدد الزيارات المحفوظة")

    def test_a_copy_leaves_the_messages_and_the_activity_alone(self):
        visit = self.visit(1)
        self.client.get(reverse("list"))
        self.client.post(reverse("evaluation_night", args=[visit.pk]), {"night": "1"})   # leaves a message waiting
        before = Profile.objects.filter(user=self.admin_user).values_list("activity", flat=True).first()
        copy = self.client.get(reverse("detail", args=[visit.pk]), **COPY)
        self.assertContains(copy, 'data-copy="1"')
        self.assertContains(copy, 'id="copyBar"')
        self.assertNotContains(copy, 'class="toasts"')
        self.assertEqual(Profile.objects.filter(user=self.admin_user).values_list("activity", flat=True).first(), before)
        page = self.client.get(reverse("detail", args=[visit.pk]))
        self.assertContains(page, 'class="toasts"')
        self.assertNotContains(page, 'id="copyBar"')

    def test_the_service_worker_has_both_parts(self):
        body = self.client.get("/sw.js").content.decode()
        self.assertIn("FORMS_CACHE =", body)
        self.assertIn("VISITS_CACHE =", body)


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class OfflineVisitsBrowserTests(StaticLiveServerTestCase):
    """The user only sees reports (doesn't fill them in), so the phone doesn't fetch the empty forms at the same time:
    the test server answers over one SQLite connection, where requests at the same moment can break each other."""

    KEPT = """async (n) => {
      const name = (await caches.keys()).find((k) => k.startsWith('qa-visits-'));
      const hit = name && await (await caches.open(name)).match('/offline/kept.json');
      const kept = hit ? await hit.json() : null;
      return !!kept && kept.at > 0 && kept.visits.length === n;
    }"""

    def setUp(self):
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
        self.addCleanup(general.forget)
        self.branch = Branch.objects.create(name="فرع التجربة")
        self.user = User.objects.create_user("phone", password="x")
        Profile.objects.create(user=self.user, role="viewer", all_branches=True)
        today = timezone.localdate()
        older = Evaluation.objects.create(branch=self.branch, date=today - datetime.timedelta(days=5),
                                          created_by=self.user, status="closed")
        line = EvaluationLine.objects.create(evaluation=older, item_name="نظافة الثلاجة", max_score=2, rating=0,
                                             problem=True)
        self.action = CorrectiveAction.objects.create(evaluation=older, line=line, preventive="جدول تنظيف",
                                                      updated_at=timezone.now(), review="accepted")
        self.visit = Evaluation.objects.create(branch=self.branch, date=today, created_by=self.user, status="approved")
        client = Client()
        client.force_login(self.user)
        self.session = client.cookies["sessionid"].value

    NO_COPIES = "async () => !(await caches.keys()).some((k) => k.startsWith('qa-visits-'))"

    def wait_true(self, page, check):
        """Asks again until the async `check` says true. (Playwright's wait_for_function doesn't wait for an async one:
        the promise itself counts as true, so it returns at once.)"""
        for _ in range(200):
            if page.evaluate(*check):
                return
            page.wait_for_timeout(100)
        self.fail(f"still not true after 20 seconds: {check[0]}")

    def wait_kept(self, page, count):
        self.wait_true(page, (self.KEPT, count))

    def test_a_visit_never_opened_opens_with_no_connection(self):
        set_general(offline_visits=2)
        url = self.live_server_url
        detail = reverse("detail", args=[self.visit.pk])
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None)
            context = browser.new_context(viewport={"width": 320, "height": 640})
            context.add_cookies([{"name": "sessionid", "value": self.session, "url": url}])
            page = context.new_page()
            page.goto(url + reverse("help"), wait_until="networkidle")
            self.wait_kept(page, 2)

            # no connection: «التقييمات» lists the visits kept on the phone, and one opens from there
            context.set_offline(True)
            page.goto(url + reverse("list"))
            expect(page.locator("#keptVisits .card")).to_have_count(2)
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 320)
            page.click(f'#keptVisits a[href="{detail}"]')
            expect(page.locator("#copyBar")).to_contain_text("نسخة محفوظة النهارده")
            expect(page.locator("h1")).to_have_text("فرع التجربة")
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 320)
            expect(page.locator(".detail-hero .acts a.btn").first).to_have_attribute("aria-disabled", "true")

            # the answers wait on the phone, and are still there when the copy is opened again
            page.check(f"input[name=verify_{self.action.pk}][value=done]")
            page.click("#verifyForm .acts .btn")
            expect(page.locator("#syncBar")).to_contain_text("تأكيد إجراءات")
            page.reload()
            expect(page.locator(f"input[name=verify_{self.action.pk}][value=done]")).to_be_checked()

            context.set_offline(False)
            expect(page.locator(".toast.success")).to_contain_text("اترفع تأكيد إجراءات")
            self.action.refresh_from_db()
            self.assertEqual(self.action.verify, "done")

            # the setting goes down to 0: the next page forgets the copies
            page.wait_for_load_state("networkidle")
            set_general(offline_visits=0)
            page.goto(url + reverse("help"), wait_until="networkidle")
            self.wait_true(page, (self.NO_COPIES,))
            browser.close()

    def test_the_copies_go_when_the_person_is_signed_out(self):
        url = self.live_server_url
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None)
            context = browser.new_context()
            context.add_cookies([{"name": "sessionid", "value": self.session, "url": url}])
            page = context.new_page()
            page.goto(url + reverse("help"), wait_until="networkidle")
            self.wait_kept(page, 2)
            context.clear_cookies()   # as when the account is opened on another phone, or stopped
            page.goto(url + reverse("list"), wait_until="networkidle")
            self.wait_true(page, (self.NO_COPIES,))
            context.set_offline(True)
            page.goto(url + reverse("detail", args=[self.visit.pk]))
            expect(page.locator("body")).to_contain_text("مفيش نت دلوقتي")
            expect(page.locator("body")).not_to_contain_text("فرع التجربة")
            browser.close()
