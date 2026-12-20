"""«متابعة الإجراءات التصحيحية» on the dashboard (capa_follow.py): answered on time / late, still open or overdue,
closed without the branch manager's answer, per branch and per branch manager, and its settings."""
import datetime

from django.urls import reverse
from django.utils import timezone

from .. import capa_follow, general
from ..models import Evaluation, GeneralSettings
from .helpers import ApprovalSetup, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class _Visits(ApprovalSetup):
    """A branch with its people (ApprovalSetup) and approved visits that need a corrective action."""

    def approved_visit(self, days_ago=1, ra=0):
        """A visit `days_ago` days back with item A rated `ra`, approved by the quality manager."""
        day = timezone.localdate() - datetime.timedelta(days=days_ago)
        self.save_visit(ra=ra, date=day)
        e = Evaluation.objects.get(date=day)
        self.approve(e)
        e.refresh_from_db()
        return e

    def numbers(self, now=None):
        today = timezone.localdate()
        return capa_follow.follow([self.branch.pk], today - datetime.timedelta(days=30), today, "quality", now=now)


class CapaFollowTests(_Visits):

    def test_on_time_answer(self):
        e = self.approved_visit()
        self.write_capa(e)
        t = self.numbers()["total"]
        self.assertEqual((t["total"], t["on_time"], t["answered"], t["on_time_pct"], t["answer_pct"]),
                         (1, 1, 1, 100, 100))
        self.assertEqual((t["items"], t["written"]), (1, 1))

    def test_open_then_overdue_when_the_deadline_passes(self):
        self.approved_visit()
        t = self.numbers()["total"]
        self.assertEqual((t["waiting"], t["overdue"], t["open"], t["on_time_pct"]), (1, 0, 1, None))
        later = timezone.now() + datetime.timedelta(days=30)
        t = self.numbers(now=later)["total"]
        self.assertEqual((t["waiting"], t["overdue"], t["answer_pct"]), (0, 1, 0))

    def test_closed_by_a_newer_visit_without_an_answer(self):
        self.approved_visit(days_ago=3)
        self.approved_visit(days_ago=1)   # same item still a problem: the old one closes without an answer
        t = self.numbers()["total"]
        self.assertEqual((t["superseded"], t["closed_silent"], t["superseded_silent"]), (1, 1, 1))
        self.assertEqual(t["open"], 1)    # the newer visit waits for its own action

    def test_closed_when_the_last_deadline_passed(self):
        e = self.approved_visit()
        Evaluation.objects.filter(pk=e.pk).update(status="closed", capa_missed=True)
        t = self.numbers()["total"]
        self.assertEqual((t["missed"], t["closed_silent"], t["answer_pct"]), (1, 1, 0))

    def test_per_branch_and_per_branch_manager(self):
        e = self.approved_visit()
        self.write_capa(e)
        data = self.numbers()
        self.assertEqual([r["branch"] for r in data["branches"]], [self.branch])
        self.assertEqual([(p["name"], p["on_time"]) for p in data["people"]], [("bm", 1)])

    def test_nothing_to_follow(self):
        self.assertTrue(self.numbers()["empty"])
        self.approved_visit(ra=2)   # no problem: no corrective action
        self.assertTrue(self.numbers()["empty"])


class CapaFollowPageTests(_Visits):
    """The part on the dashboard page, and its settings in «الإعدادات العامة»."""

    def page(self, who):
        self.client.force_login(who)
        today = timezone.localdate()
        return self.client.get(reverse("dashboard"), {"p": "custom", "to": today.isoformat(),
                                                      "from": (today - datetime.timedelta(days=30)).isoformat()})

    def setting(self, **values):
        self.addCleanup(general.forget)
        GeneralSettings.objects.filter(pk=GeneralSettings.get().pk).update(**values)
        general.forget()

    def test_shown_to_the_quality_manager_only(self):
        self.approved_visit()
        self.assertContains(self.page(self.qm), "متابعة الإجراءات التصحيحية")
        self.assertNotContains(self.page(self.insp), "متابعة الإجراءات التصحيحية")

    def test_switched_off_from_the_settings(self):
        self.approved_visit()
        self.setting(dash_capa=False)
        self.assertNotContains(self.page(self.qm), "متابعة الإجراءات التصحيحية")

    def test_number_of_rows_from_the_settings(self):
        from ..models import Branch, Profile
        self.approved_visit()
        other = Branch.objects.create(name="الشروق")
        Profile.objects.filter(user=self.insp).first().branches.add(other)
        day = timezone.localdate() - datetime.timedelta(days=2)
        self.client.force_login(self.insp)
        self.client.post(reverse("entry"), {"branch": other.pk, "date": day.isoformat(),
                                            f"item_{self.a.pk}": "2", f"item_{self.b.pk}": "2"})
        e = Evaluation.objects.get(branch=other)
        Evaluation.objects.filter(pk=e.pk).update(approved_at=timezone.now())
        e.lines.filter(item=self.a).update(rating=0)
        from ..models import CorrectiveAction
        CorrectiveAction.objects.create(evaluation=e, line=e.lines.get(item=self.a))
        Evaluation.objects.filter(pk=e.pk).update(status="capa")
        today = timezone.localdate()
        span = (today - datetime.timedelta(days=30), today)
        self.assertEqual(len(capa_follow.follow([self.branch.pk, other.pk], *span, "quality")["branches"]), 2)
        self.setting(dash_capa_rows=1)
        data = capa_follow.follow([self.branch.pk, other.pk], *span, "quality")
        self.assertEqual((len(data["branches"]), data["branches_more"]), (1, 1))

    def test_off_when_the_report_has_no_corrective_action(self):
        from ..models import ApprovalPolicy
        self.approved_visit()
        ApprovalPolicy.objects.filter(kind="quality").update(capa=False)
        self.assertIsNone(self.numbers())
