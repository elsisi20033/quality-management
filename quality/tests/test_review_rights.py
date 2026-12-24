"""Who may review a corrective action, and what happens to an item changed after it was accepted."""
import datetime

from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from .. import workflow
from ..models import (
    CorrectiveAction, Delegation, Department, DeptAction, Evaluation, EvaluationLine, Profile, Role,
)
from .helpers import ApprovalSetup, setUpModule, tearDownModule  # noqa: F401


class ReviewRightsTests(ApprovalSetup):
    def report(self, status="capa_review", **more):
        e = Evaluation.objects.create(branch=self.branch, date=timezone.localdate(), created_by=self.insp,
                                      status=status, **more)
        line = EvaluationLine.objects.create(evaluation=e, item=self.a, item_name="بند", rating=0, max_score=1,
                                             problem=True)
        return e, CorrectiveAction.objects.create(evaluation=e, line=line, answer="action", cause="س",
                                                  immediate="ف", preventive="و", updated_by=self.bm,
                                                  updated_at=timezone.now())

    def stand_in(self, substitute):
        today = timezone.localdate()
        Delegation.objects.create(absent=self.qm, substitute=substitute, start=today,
                                  end=today + datetime.timedelta(days=2))

    def test_branch_manager_standing_in_does_not_review_their_own_action(self):
        e, _ = self.report()
        self.stand_in(self.bm)
        self.assertFalse(workflow.may_review_capa(self.bm, e))
        self.assertTrue(workflow.may_review_capa(self.qm, e))

    def test_other_substitute_still_reviews(self):
        e, _ = self.report()
        other = User.objects.create_user("other", password="x")
        Profile.objects.create(user=other, role="viewer")
        self.stand_in(other)
        self.assertTrue(workflow.may_review_capa(other, e))

    def test_substitute_does_not_approve_a_report_they_changed(self):
        e, _ = self.report(status="pending")
        other = User.objects.create_user("other", password="x")
        Profile.objects.create(user=other, role="viewer")
        self.stand_in(other)
        self.assertTrue(workflow.may_approve(other, e))
        e.updated_by = other
        self.assertFalse(workflow.may_approve(other, e))

    def test_accepted_item_is_reviewed_again_when_it_changes(self):
        e, a = self.report(status="capa_returned")
        CorrectiveAction.objects.filter(pk=a.pk).update(review="accepted")
        self.client.force_login(self.bm)
        self.client.post(reverse("capa_item_save", args=[e.pk, a.pk]), {f"cause_{a.pk}": "س"})
        a.refresh_from_db()
        self.assertEqual(a.review, "accepted")   # nothing changed in it
        self.client.post(reverse("capa_item_save", args=[e.pk, a.pk]), {f"cause_{a.pk}": "سبب تاني"})
        a.refresh_from_db()
        self.assertEqual((a.cause, a.review), ("سبب تاني", ""))

    def test_whole_form_leaves_a_closed_item_alone(self):
        e, a = self.report(status="capa_returned")
        CorrectiveAction.objects.filter(pk=a.pk).update(unanswered=True)
        self.client.force_login(self.bm)
        self.client.post(reverse("capa", args=[e.pk]), {"action": "save", f"cause_{a.pk}": "سبب تاني"})
        a.refresh_from_db()
        self.assertEqual(a.cause, "س")

    def test_ready_answers_come_from_accepted_actions_only(self):
        _, draft = self.report(status="capa")
        self.assertEqual(workflow.suggestions(Evaluation(pk=0), {self.a.pk}), {})
        CorrectiveAction.objects.filter(pk=draft.pk).update(review="accepted", cause="سبب مقبول")
        got = workflow.suggestions(Evaluation(pk=0), {self.a.pk})
        self.assertEqual(got[self.a.pk]["cause"], ["سبب مقبول"])


class DepartmentAnswerTests(ApprovalSetup):
    def setUp(self):
        super().setUp()
        self.dept = Department.objects.create(name="التوصيل")
        self.other = Department.objects.create(name="المخازن")
        Role.objects.create(code="t_store", name="مخزن", department=self.other)
        self.e = Evaluation.objects.create(branch=self.branch, date=timezone.localdate(), created_by=self.insp,
                                           status="closed")
        self.line = EvaluationLine.objects.create(evaluation=self.e, item=self.a, item_name="بند", rating=0,
                                                  max_score=1, problem=True)

    def test_opening_the_settings_does_not_answer_for_a_department(self):
        u = User.objects.create_user("store", password="x")
        Profile.objects.create(user=u, role="t_store", all_branches=True,
                               caps=["dept_items.view", "dept_items.edit", "approval_settings.view"])
        owned = DeptAction.objects.create(evaluation=self.e, line=self.line, dept=self.dept)
        cause = CorrectiveAction.objects.create(evaluation=self.e, line=self.line, dept=self.dept,
                                                dept_at=timezone.now())
        self.client.force_login(u)
        data = {"cause": "س", "immediate": "ف", "preventive": "و"}
        self.assertEqual(self.client.post(reverse("owned_item_send", args=[owned.pk]), data).status_code, 403)
        self.assertEqual(self.client.post(reverse("dept_item_answer", args=[cause.pk]), {"reply": "x"}).status_code, 403)

    def test_only_the_first_answer_counts(self):
        from ..causes.routing import answer
        a = CorrectiveAction.objects.create(evaluation=self.e, line=self.line, dept=self.dept, dept_at=timezone.now())
        stale = CorrectiveAction.objects.get(pk=a.pk)
        self.assertTrue(answer(a, self.qm, "الأول"))
        self.assertFalse(answer(stale, self.bm, "التاني"))
        a.refresh_from_db()
        self.assertEqual(a.dept_reply, "الأول")
