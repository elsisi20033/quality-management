"""PDF and Excel reports made in the background (quality/exports/): asking, making, the notification, the file,
who may see it, and the settings (on / off, how many at once, stuck after, kept how many days)."""
import datetime
import io
import os
import unittest

from django.contrib.auth.models import User
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone

from .. import exports
from ..models import Branch, GeneralSettings, Notification, ReportExport
from .helpers import (  # noqa: F401  (run before / after this file's tests)
    TMP_MEDIA,
    LoggedIn,
    setUpModule,
    tearDownModule,
)

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # not installed: the browser test is skipped
    sync_playwright = None


def _set(**values):
    s = GeneralSettings.get()
    for k, v in values.items():
        setattr(s, k, v)
    s.save()


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class ExportTests(LoggedIn):
    def setUp(self):
        self.branch = Branch.objects.create(name="البستان")

    def ask(self, fmt="xlsx", **extra):
        r = self.client.post(reverse("export_start"), {"fmt": fmt, "branch": self.branch.pk, "from": "2026-11-01",
                                                       "to": "2026-11-30", "sort": "new", **extra},
                             headers={"x-requested-with": "fetch"})
        return r

    def test_ask_make_notify_and_open(self):
        r = self.ask()
        self.assertEqual(r.status_code, 200)
        job = ReportExport.objects.get()
        self.assertEqual((r.json()["status"], job.status, job.user, job.source), ("waiting", "waiting", self.admin_user, "list"))
        self.assertEqual(job.params, {"report": "", "branch": str(self.branch.pk), "from": "2026-11-01", "to": "2026-11-30"})
        self.assertIn("البستان", job.title)
        exports.work_now()
        job.refresh_from_db()
        self.assertEqual(job.status, "done")
        self.assertTrue(job.filename.endswith(".xlsx"))
        n = Notification.objects.get(user=self.admin_user)
        self.assertEqual((n.url, n.kind), (reverse("export_file", args=[job.pk]), "exports"))
        self.assertIn("التقرير جاهز", n.text)
        status = self.client.get(reverse("export_status", args=[job.pk])).json()
        self.assertEqual(status["file"], reverse("export_file", args=[job.pk]))
        f = self.client.get(reverse("export_file", args=[job.pk]))
        self.assertIn("spreadsheetml", f["Content-Type"])
        from openpyxl import load_workbook
        load_workbook(io.BytesIO(b"".join(f.streaming_content)))
        self.assertContains(self.client.get(reverse("exports")), "افتحه")

    def test_pdf(self):
        self.ask("pdf")
        exports.work_now()
        job = ReportExport.objects.get()
        self.assertEqual(job.status, "done")
        f = self.client.get(reverse("export_file", args=[job.pk]))
        self.assertTrue(b"".join(f.streaming_content).startswith(b"%PDF"))

    def test_plain_form_goes_to_my_reports(self):
        r = self.client.post(reverse("export_start"), {"fmt": "pdf"})
        self.assertRedirects(r, reverse("exports"))

    def test_unknown_format(self):
        self.assertEqual(self.ask("docx").status_code, 404)

    def test_only_the_person_who_asked_sees_it(self):
        self.ask()
        exports.work_now()
        job = ReportExport.objects.get()
        other = User.objects.create_superuser("other", "", "x")
        self.client.force_login(other)
        self.assertEqual(self.client.get(reverse("export_file", args=[job.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("export_status", args=[job.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("exports")), job.title)

    def test_no_export_permission(self):
        from ..models import Profile
        u = User.objects.create_user("worker", password="x")
        Profile.objects.create(user=u, role="")
        self.client.force_login(u)
        self.assertEqual(self.ask().status_code, 403)
        self.assertFalse(ReportExport.objects.exists())

    def test_failure_tells_the_person(self):
        self.ask()
        job = ReportExport.objects.get()
        from unittest import mock
        with mock.patch("quality.views.export.make_xlsx", side_effect=RuntimeError("boom")):
            exports.work_now()
        job.refresh_from_db()
        self.assertEqual(job.status, "failed")
        # (the system admin also gets «خطأ جديد»: quality/errors/)
        self.assertEqual(Notification.objects.filter(user=self.admin_user, text__contains="محصلش").count(), 1)

    def test_ready_alert_can_be_switched_off(self):
        from .. import alerts
        alerts.save("exports.ready", False, [], "")
        self.ask()
        exports.work_now()
        self.assertEqual(ReportExport.objects.get().status, "done")
        self.assertFalse(Notification.objects.exists())

    def test_ready_alert_text_can_change(self):
        from .. import alerts
        alerts.save("exports.ready", True, [], "خلص {التقرير}")
        self.ask()
        exports.work_now()
        self.assertTrue(Notification.objects.get().text.startswith("خلص تقرير"))

    def test_how_many_at_once_is_a_setting(self):
        self.ask()
        self.ask()
        first, second = ReportExport.objects.order_by("id")
        ReportExport.objects.filter(pk=first.pk).update(status="working", started_at=timezone.now())
        _set(export_parallel=1)
        self.assertIsNone(exports.runner._next())
        _set(export_parallel=2)
        self.assertEqual(exports.runner._next(), second)

    def test_stuck_and_old_reports_by_settings(self):
        self.ask()
        self.ask()
        stuck, old = ReportExport.objects.order_by("id")
        now = timezone.now()
        ReportExport.objects.filter(pk=stuck.pk).update(status="working", started_at=now - datetime.timedelta(minutes=30))
        ReportExport.objects.filter(pk=old.pk).update(status="done", created_at=now - datetime.timedelta(days=5))
        _set(export_stuck_min=60, export_keep_days=7)
        exports.tidy(now)
        self.assertEqual(ReportExport.objects.get(pk=stuck.pk).status, "working")
        self.assertTrue(ReportExport.objects.filter(pk=old.pk).exists())
        _set(export_stuck_min=20, export_keep_days=3)
        exports.tidy(now)
        self.assertEqual(ReportExport.objects.get(pk=stuck.pk).status, "failed")
        self.assertFalse(ReportExport.objects.filter(pk=old.pk).exists())

    def test_buttons_follow_the_background_setting(self):
        from ..general import forget
        _set(export_background=True)
        forget()
        page = self.client.get(reverse("list"))
        self.assertContains(page, 'data-export="pdf"')
        self.assertContains(page, reverse("exports"))
        _set(export_background=False)
        forget()
        page = self.client.get(reverse("list"))
        self.assertNotContains(page, "data-export")
        self.assertContains(page, reverse("report_pdf"))   # made while the person waits, as before

    def test_settings_page_has_the_section_and_alerts(self):
        page = self.client.get(reverse("general_settings"))
        self.assertContains(page, "تقارير PDF والإكسيل")
        self.assertContains(page, "التقرير جاهز")


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class ExportBoxBrowserTests(StaticLiveServerTestCase):
    """The «⏳ بنجهّز التقرير» box of exports.js (needs Playwright, like test_mobile_layout.py)."""

    def setUp(self):
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"   # Playwright runs its own event loop
        self.user = User.objects.create_superuser("boss", "", "x")
        client = Client()
        client.force_login(self.user)
        self.session = client.cookies["sessionid"].value
        # still waiting: the worker threads are off in tests, so it stays waiting
        self.job = ReportExport.objects.create(user=self.user, fmt="pdf", title="تقرير الجودة")

    def test_closed_box_stays_closed(self):
        check = reverse("export_status", args=[self.job.pk])
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None)
            context = browser.new_context()
            context.add_cookies([{"name": "sessionid", "value": self.session, "url": self.live_server_url}])
            page = context.new_page()
            page.goto(self.live_server_url + reverse("list"))
            page.evaluate(f"localStorage.setItem('qa-exports', JSON.stringify([{{check: '{check}'}}]))")
            page.reload()
            page.wait_for_selector(".exp-toast")          # the request from an earlier page comes back
            page.click(".exp-toast button")
            page.wait_for_timeout(7000)                    # two more rounds of asking the server
            self.assertEqual(page.locator(".exp-toast").count(), 0)
            page.reload()
            page.wait_for_timeout(4000)
            self.assertEqual(page.locator(".exp-toast").count(), 0)
            browser.close()
