"""«الفروع اللي محتاجة زيارة» on the visit plan (plan_priority.py): points for recurring problems, complaints, a low
last grade and the weeks since the last visit, each weighed from «الإعدادات العامة»."""
import datetime

from django.urls import reverse
from django.utils import timezone

from .. import general, plan_priority
from ..models import Branch, Complaint, GeneralSettings
from .helpers import ApprovalSetup, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class PlanPriorityTests(ApprovalSetup):

    def setting(self, **values):
        self.addCleanup(general.forget)
        GeneralSettings.objects.filter(pk=GeneralSettings.get().pk).update(**values)
        general.forget()

    def visit(self, days_ago, ra, branch=None):
        self.save_visit(ra=ra, rb=2, date=timezone.localdate() - datetime.timedelta(days=days_ago))

    def complaint(self, branch):
        return Complaint.objects.create(date=timezone.localdate(), branch=branch, phone="01000000000",
                                        channel="Hotline", type="جودة", cause="البرودة", responsible="الفرع - تجهيز",
                                        details="بارد", action="اعتذار وتوضيح فقط", reply="تقبل الاعتذار")

    def test_reasons_and_order(self):
        quiet = Branch.objects.create(name="الهادي")
        self.visit(10, 0)
        self.visit(3, 0)                               # item A a problem twice: one recurring problem
        rows = plan_priority.needs_visit([self.branch, quiet], timezone.localdate(), self.qm)
        self.assertEqual(rows[0]["branch"], quiet)     # never visited: 26 weeks at weight 1
        mine = next(r for r in rows if r["branch"] == self.branch)
        self.assertIn("1 مشكلة متكررة", mine["why"])

    def test_weights_come_from_the_settings(self):
        quiet = Branch.objects.create(name="الهادي")
        self.visit(3, 0)
        self.complaint(self.branch)
        self.setting(plan_w_days=0, plan_w_complaint=50)
        rows = plan_priority.needs_visit([self.branch, quiet], timezone.localdate(), self.qm)
        self.assertEqual([r["branch"] for r in rows], [self.branch])   # the quiet one has no points left
        self.assertIn("1 شكوى", rows[0]["why"])

    def test_switched_off(self):
        self.setting(plan_suggest=0)
        self.assertEqual(plan_priority.needs_visit([self.branch], timezone.localdate(), self.qm), [])

    def test_shown_on_the_plan_page_to_a_planner(self):
        self.client.force_login(self.qm)
        page = self.client.get(reverse("plan")).content.decode()
        self.assertIn("الفروع اللي محتاجة زيارة", page)
