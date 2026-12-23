"""«متابعة الإجراءات التصحيحية» on the dashboard (capa_follow.py): answered on time / late, still open or overdue,
closed without an answer, per branch (and per branch manager for the API), and its settings."""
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

    def numbers(self, now=None, **extra):
        today = timezone.localdate()
        return capa_follow.follow([self.branch.pk], today - datetime.timedelta(days=30), today, "quality", now=now,
                                  **extra)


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
        data = self.numbers(with_people=True)
        self.assertEqual([r["branch"] for r in data["branches"]], [self.branch])
        self.assertEqual([(p["name"], p["on_time"]) for p in data["people"]], [("bm", 1)])
        self.assertEqual(self.numbers()["people"], [])   # the dashboard doesn't ask for the managers

    def test_the_bar_counts_each_state_without_the_empty_ones(self):
        self.approved_visit(days_ago=3)
        self.approved_visit(days_ago=1)   # closes the first one with no answer, and waits for its own
        data = self.numbers()
        self.assertEqual([(p["css"], p["count"]) for p in data["bar"]], [("silent", 1), ("waiting", 1)])
        self.assertEqual(data["branches"][0]["bar"], data["bar"])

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

    def test_the_card_shows_the_branches_and_no_managers(self):
        self.approved_visit()
        page = self.page(self.qm)
        card = page.content.decode().split('id="capa-follow"')[1].split("</section>")[0]
        self.assertIn(self.branch.name, card)
        self.assertIn(f"branch={self.branch.pk}", card)   # the branch's name opens the dashboard on it
        self.assertNotIn("مدير", card)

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


class CapaEffectTests(_Visits):
    """«فعالية الإجراء»: an accepted action whose problem came back in the branch's next visit, or was marked
    «متنفذش», didn't hold; the days counted come from «إعدادات الاعتماد»."""

    def closed_visit(self, days_ago):
        e = self.approved_visit(days_ago=days_ago)
        self.write_capa(e)
        self.client.force_login(self.qm)
        self.client.post(reverse("capa", args=[e.pk]), {"action": "accept"})
        e.refresh_from_db()
        self.assertEqual(e.status, "closed")
        return e

    def test_the_problem_came_back(self):
        self.closed_visit(days_ago=6)
        self.approved_visit(days_ago=2, ra=0)
        t = self.numbers()["total"]
        self.assertEqual((t["effect_checked"], t["effect_back"], t["effect_pct"]), (1, 1, 0))

    def test_the_problem_didnt_come_back(self):
        self.closed_visit(days_ago=6)
        self.approved_visit(days_ago=2, ra=2)
        t = self.numbers()["total"]
        self.assertEqual((t["effect_checked"], t["effect_back"], t["effect_pct"]), (1, 0, 100))

    def test_marked_not_done_in_a_later_visit(self):
        e = self.closed_visit(days_ago=6)
        e.actions.update(verify="not_done")
        self.assertEqual(self.numbers()["total"]["effect_back"], 1)

    def test_a_later_visit_past_the_days_isnt_counted(self):
        from ..models import ApprovalPolicy
        self.closed_visit(days_ago=6)
        self.approved_visit(days_ago=2, ra=0)
        ApprovalPolicy.objects.filter(kind="quality").update(effect_days=3)
        t = self.numbers()["total"]
        self.assertEqual((t["effect_checked"], t["effect_pct"]), (0, None))

    def test_shown_on_the_dashboard(self):
        self.closed_visit(days_ago=6)
        self.approved_visit(days_ago=2, ra=2)
        self.client.force_login(self.qm)
        today = timezone.localdate()
        page = self.client.get(reverse("dashboard"), {"p": "custom", "to": today.isoformat(),
                                                      "from": (today - datetime.timedelta(days=30)).isoformat()})
        self.assertContains(page, "فعالية الإجراء")


class DigestCapaTests(_Visits):
    """The weekly report's part «الرد على الإجراءات التصحيحية», switched on and off from its settings."""

    def test_in_the_weekly_report_and_switched_off(self):
        from ..digest import build
        from ..models import DigestSettings, week_start
        e = self.approved_visit(days_ago=1)
        self.write_capa(e)
        ds = DigestSettings.get()
        start = week_start(e.date)
        data = build(start, ds)
        self.assertEqual([c["t"].key for c in data["capa"]], ["quality"])
        self.assertEqual(data["capa"][0]["d"]["branches"][0]["branch"], self.branch)
        ds.include_capa = False
        self.assertIsNone(build(start, ds)["capa"])
