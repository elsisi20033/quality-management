"""A newer visit of the branch closes the corrective actions an older visit still waits for: «المشكلة اتكررت في
زيارة يوم …» (still a problem: asked in the newer visit only) or «اتحلت في زيارة يوم …»."""
import datetime

from django.test import TestCase
from django.urls import reverse

from ..models import Evaluation
from .helpers import setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)
from . import test_approval   # the module, so its tests don't run twice from here


class NewerVisitTests(TestCase):
    setUp = test_approval.ApprovalTests.setUp
    user = test_approval.ApprovalTests.user
    save_visit = test_approval.ApprovalTests.save_visit
    notes = test_approval.ApprovalTests.notes
    approve = test_approval.ApprovalTests.approve
    write_capa = test_approval.ApprovalTests.write_capa

    def old_visit(self, approve=True):
        """Yesterday's visit, item A rated 0 (a problem), approved: waits for its corrective action."""
        day = self.date - datetime.timedelta(days=1)
        self.save_visit(ra=0, date=day)
        e = Evaluation.objects.get(date=day)
        if approve:
            self.approve(e)
            e.refresh_from_db()
        return e

    def new_visit(self, ra):
        self.save_visit(ra=ra)
        e = Evaluation.objects.get(date=self.date)
        self.approve(e)
        e.refresh_from_db()
        return e

    def test_still_a_problem_closes_the_old_one_as_recurring(self):
        old = self.old_visit()
        self.assertEqual(old.status, "capa")
        new = self.new_visit(ra=0)
        old.refresh_from_db()
        a = old.actions.get()
        self.assertEqual((a.superseded, a.superseded_by), ("recurring", new))
        self.assertIn("المشكلة اتكررت في زيارة يوم", a.superseded_text())
        self.assertEqual(old.status, "closed")   # nothing left to do in it
        self.assertEqual(new.status, "capa")     # the newer visit's action is the one asked
        self.assertFalse(new.actions.get().superseded)
        self.assertTrue(any("قفلت 1 بند" in t for t in self.notes(self.bm)))
        self.assertTrue(any(d.get("new") == "superseded" for h in old.changes.all() for d in h.details))

    def test_fixed_in_the_newer_visit(self):
        old = self.old_visit()
        new = self.new_visit(ra=2)
        old.refresh_from_db()
        self.assertEqual((old.actions.get().superseded, old.status, new.status), ("fixed", "closed", "closed"))
        self.client.force_login(self.bm)
        r = self.client.get(reverse("capa", args=[old.pk]))
        self.assertContains(r, "المشكلة اتحلت في زيارة يوم")
        self.assertNotContains(r, f'name="cause_{old.actions.get().pk}"')   # nothing to write for it

    def test_written_action_waiting_review_is_closed_too(self):
        old = self.old_visit()
        self.write_capa(old)
        old.refresh_from_db()
        self.assertEqual(old.status, "capa_review")
        self.new_visit(ra=0)
        old.refresh_from_db()
        self.assertEqual(old.status, "closed")

    def test_open_objection_still_waits_for_its_answer(self):
        old = self.old_visit()
        a = old.actions.get()
        self.client.force_login(self.bm)
        self.client.post(reverse("capa", args=[old.pk]), {
            "action": "submit", f"dispute_set_{a.pk}": "1", f"dispute_{a.pk}": "1",
            f"dispute_reason_{a.pk}": "الثلاجة كانت في الصيانة", f"dispute_rating_{a.pk}": "2"})
        self.new_visit(ra=0)
        old.refresh_from_db()
        self.assertEqual((old.status, old.actions.get().superseded), ("capa_review", "recurring"))
        # the objection rejected: no action asked here any more, the visit closes
        self.client.force_login(self.qm)
        self.client.post(reverse("capa", args=[old.pk]), {
            "action": "reject", f"dispute_ok_{a.pk}": "0", f"dispute_reply_{a.pk}": "الصورة واضحة"})
        old.refresh_from_db()
        self.assertEqual(old.status, "closed")

    def test_older_visit_approved_after_the_newer_one(self):
        old = self.old_visit(approve=False)
        self.assertEqual(old.status, "pending")
        self.new_visit(ra=2)
        self.approve(old)
        old.refresh_from_db()
        self.assertEqual((old.status, old.actions.get().superseded), ("closed", "fixed"))

    def test_other_branch_is_not_touched(self):
        from ..models import Branch
        old = self.old_visit()
        other = Branch.objects.create(name="الشروق")
        Evaluation.objects.filter(pk=old.pk).update(branch=other)
        self.new_visit(ra=0)
        old.refresh_from_db()
        self.assertEqual((old.status, old.actions.get().superseded), ("capa", ""))
