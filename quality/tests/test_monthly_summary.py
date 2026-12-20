"""«ملخص الشهر» (monthly_summary.py): Claude's paragraph per branch through the MCP tools, waiting for a manager's
approval or going in on its own (MonthlySettings.summary_mode), the review page, and the monthly report showing it."""
import datetime
from unittest import mock

from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from .. import api_more, monthly, monthly_summary
from ..api import ApiError
from ..models import Branch, MonthlySettings, MonthlySummary, Notification, Profile
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class MonthlySummaryTests(LoggedIn):

    def setUp(self):
        self.branch = Branch.objects.create(name="البستان")
        self.qm = User.objects.create_user("qm", password="x")
        Profile.objects.create(user=self.qm, role="quality_manager")
        self.insp = User.objects.create_user("insp", password="x")
        Profile.objects.create(user=self.insp, role="inspector").branches.set([self.branch])
        self.month = monthly_summary.default_month()

    def mode(self, value):
        ms = MonthlySettings.get()
        ms.summary_mode = value
        ms.save()

    def write(self, text="الفرع اتحسن في النظافة، والثلاجة لسه مشكلة متكررة.", user=None):
        return api_more.save_summary(None, self.branch.pk, text, None, user=user or self.qm)

    def test_the_task_lists_the_branches_and_the_instructions(self):
        task = api_more.data_summary_task(None, user=self.qm)
        self.assertEqual(task["mode"], "review")
        self.assertEqual(task["month"], self.month)
        self.assertIn("فقرة قصيرة", task["instructions"])
        self.assertIn({"id": self.branch.pk, "name": "البستان", "written": None}, task["branches"])

    def test_review_mode_waits_for_approval_and_tells_the_managers_once(self):
        out = self.write()
        self.assertEqual(out["status"], "draft")
        self.assertEqual(monthly_summary.approved_text(self.branch, self.month), "")
        self.write("نص تاني")
        self.assertEqual(Notification.objects.filter(user=self.qm, text__contains="ملخص").count(), 1)
        s = MonthlySummary.objects.get()
        self.client.force_login(self.qm)
        self.client.post(reverse("monthly_summaries"), {"month": f"{self.month:%Y-%m}", "id": s.pk,
                                                         "action": "approve", "text": "نص بعد التعديل"})
        self.assertEqual(monthly_summary.approved_text(self.branch, self.month), "نص بعد التعديل")

    def test_auto_mode_goes_in_at_once_and_remakes_a_made_report(self):
        self.mode("auto")
        with mock.patch.object(monthly, "make_one") as remake:
            from ..models import MonthlyReport
            MonthlyReport.objects.create(branch=self.branch, month=self.month, pdf="monthly/x.pdf")
            self.assertEqual(self.write()["status"], "approved")
            remake.assert_called_once()
        self.assertIn("الثلاجة", monthly_summary.approved_text(self.branch, self.month))

    def test_off_takes_nothing(self):
        self.mode("off")
        with self.assertRaises(ApiError):
            self.write()
        self.assertFalse(MonthlySummary.objects.exists())

    def test_needs_the_monthly_report_settings_permission(self):
        with self.assertRaises(ApiError):
            self.write(user=self.insp)
        self.client.force_login(self.insp)
        self.assertEqual(self.client.get(reverse("monthly_summaries")).status_code, 403)

    def test_the_monthly_report_shows_the_approved_paragraph(self):
        self.mode("auto")
        self.write("ملخص للتجربة")
        data = monthly.build(self.branch, self.month, timezone.now())
        self.assertEqual(data["ai_summary"], "ملخص للتجربة")
        other = monthly.build(self.branch, self.month - datetime.timedelta(days=40), timezone.now())
        self.assertEqual(other["ai_summary"], "")

    def test_the_mode_is_saved_from_the_monthly_page(self):
        self.client.force_login(self.qm)
        self.client.post(reverse("monthly"), {"kind": "settings", "day": "1", "send_time": "09:00",
                                              "summary_mode": "auto", "summary_hint": "اكتب سطرين بس"})
        ms = MonthlySettings.get()
        self.assertEqual((ms.summary_mode, ms.summary_hint), ("auto", "اكتب سطرين بس"))
