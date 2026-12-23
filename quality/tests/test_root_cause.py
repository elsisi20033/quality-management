"""A problem that keeps coming back after its corrective actions (workflow/repeats.py): the root cause and a preventive
action different from all the earlier ones."""
import datetime

from django.urls import reverse

from .. import workflow
from ..models import ApprovalPolicy, CorrectiveAction, Evaluation
from .helpers import ApprovalSetup, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class RootCauseTests(ApprovalSetup):

    def setUp(self):
        super().setUp()
        workflow.policy("quality")
        self.today = self.date

    def visit_on(self, days_ago, preventive=None):
        """An approved visit with item A a problem; with `preventive` its action is sent too."""
        self.date = self.today - datetime.timedelta(days=days_ago)
        self.save_visit()
        e = self.visit()
        self.approve(e)
        if preventive:
            self.write_capa(e, preventive=preventive)
        return Evaluation.objects.get(pk=e.pk)

    def set_policy(self, **values):
        ApprovalPolicy.objects.filter(kind="quality").update(**values)

    def twice_before(self):
        self.visit_on(8, "جدول يومي")
        self.visit_on(4, "مشرف مسؤول")
        return self.visit_on(0)

    def test_asked_after_two_actions_and_shown_with_them(self):
        e = self.twice_before()
        self.client.force_login(self.bm)
        page = self.open(e)
        self.assertContains(page, "المشكلة رجعت بعد")
        self.assertContains(page, "جدول يومي")
        self.write_capa(e, preventive="عقد نظافة")
        e.refresh_from_db()
        self.assertEqual(e.status, "capa")   # nothing went: the root cause is missing
        a = e.actions.get()
        self.write_root(e, a, "مفيش موظف للوردية المسائية")
        e.refresh_from_db()
        a.refresh_from_db()
        self.assertEqual((e.status, a.root_cause), ("capa_review", "مفيش موظف للوردية المسائية"))
        self.client.force_login(self.qm)
        self.assertContains(self.open(e), "مفيش موظف للوردية المسائية")

    def open(self, e):
        return self.client.get(reverse("capa", args=[e.pk]))

    def write_root(self, e, a, root, preventive="عقد نظافة"):
        self.client.force_login(self.bm)
        return self.client.post(reverse("capa", args=[e.pk]), {
            "action": "submit", f"cause_{a.pk}": "سبب", f"immediate_{a.pk}": "اتنضفت", f"preventive_{a.pk}": preventive,
            f"owner_{a.pk}": "المشرف", f"due_{a.pk}": self.date.isoformat(), f"root_cause_{a.pk}": root})

    def test_an_action_from_any_earlier_time_is_refused(self):
        e = self.twice_before()
        a = e.actions.get()
        self.write_capa(e)   # the photo
        self.write_root(e, a, "سبب جذري", preventive="جدول يومي")   # the one before last
        e.refresh_from_db()
        self.assertEqual(e.status, "capa")

    def test_once_is_not_enough_unless_the_setting_says_so(self):
        self.visit_on(4, "جدول يومي")
        e = self.visit_on(0)
        a = CorrectiveAction.objects.get(evaluation=e)
        pol = lambda: ApprovalPolicy.objects.get(kind="quality")
        self.assertEqual(workflow.failed_actions(e, a, pol()), [])
        self.set_policy(root_after=1)
        self.assertEqual(len(workflow.failed_actions(e, a, pol())), 1)
        self.set_policy(root_after=0)
        self.assertEqual(workflow.failed_actions(e, a, pol()), [])

    def test_older_than_the_effect_days_or_never_sent_does_not_count(self):
        self.visit_on(8, "جدول يومي")
        self.visit_on(4)   # nothing sent
        e = self.visit_on(0)
        a, pol = e.actions.get(), ApprovalPolicy.objects.get(kind="quality")
        self.assertEqual(len(workflow.past_actions(e, a.line.item_id, pol)), 1)
        pol.effect_days = 5
        self.assertEqual(workflow.past_actions(e, a.line.item_id, pol), [])
