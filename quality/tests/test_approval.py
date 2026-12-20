"""Approving a report and its corrective action."""
import datetime

from django.urls import reverse

from ..models import (
    Evaluation,
    Profile,
)
from .helpers import ApprovalSetup, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class ApprovalTests(ApprovalSetup):
    """«إجراء اعتماد زيارة الجودة والإجراء التصحيحي»: supervisor → quality manager → branch manager → quality
    manager → closed, with operations / sector managers told and escalated to."""

    def test_approval_while_saving_keeps_the_report_locked(self):
        """The report gets approved while the inspector's save is still processing photos: the save is refused
        instead of rewriting the approved report and closing it."""
        from unittest import mock

        from ..views import (
            entry_page as views,  # the page that shrinks the photos while saving
        )
        self.save_visit(ra=0)
        e = self.visit()
        real = views.shrink

        def approve_meanwhile(up):
            out = real(up)
            Evaluation.objects.filter(pk=e.pk).update(status="capa", approved_by=self.qm)
            return out
        with mock.patch.object(views, "shrink", side_effect=approve_meanwhile):
            self.save_visit(ra=1, rb=2)
        e.refresh_from_db()
        self.assertEqual(e.status, "capa")
        self.assertEqual(e.lines.get(item=self.a).rating, 0)

    # --- stage 1 ---
    def test_supervisor_save_waits_for_quality_manager(self):
        self.save_visit()
        e = self.visit()
        self.assertEqual(e.status, "pending")
        self.assertIsNotNone(e.deadline)
        self.assertTrue(any("بانتظار اعتمادك" in t for t in self.notes(self.qm)))
        self.assertEqual(self.notes(self.bm), [])   # nothing reaches the branch before approval
        self.assertEqual(self.notes(self.ops), [])

    def test_problem_needs_photo(self):
        r = self.save_visit(photo=False)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "من غير صورة")
        self.assertFalse(Evaluation.objects.exists())

    def test_photo_rule_can_be_switched_off(self):
        from ..models import ApprovalPolicy
        ApprovalPolicy.objects.create(require_photo=False)
        self.save_visit(photo=False)
        self.assertTrue(Evaluation.objects.exists())

    # --- stage 2 ---
    def test_approve_sends_to_branch_manager_and_followers(self):
        self.save_visit()
        e = self.visit()
        self.approve(e)
        e.refresh_from_db()
        self.assertEqual(e.status, "capa")
        self.assertEqual(e.approved_by, self.qm)
        self.assertEqual(e.actions.count(), 1)   # one problem → one corrective action
        self.assertTrue(any("مطلوب إجراء تصحيحي" in t for t in self.notes(self.bm)))
        for u in (self.ops, self.sector):
            self.assertTrue(any("اتعمدت" in t and "نظافة الثلاجة" in t for t in self.notes(u)), u)

    def test_no_problems_closes_on_approval(self):
        self.save_visit(ra=2, rb=2)
        e = self.visit()
        self.approve(e)
        e.refresh_from_db()
        self.assertEqual(e.status, "closed")
        self.assertFalse(e.actions.exists())

    def test_reject_returns_to_supervisor_only(self):
        self.save_visit()
        e = self.visit()
        self.client.force_login(self.qm)
        self.client.post(reverse("evaluation_decide", args=[e.pk]), {"action": "reject", "reason": ""})
        e.refresh_from_db()
        self.assertEqual(e.status, "pending")   # a reason is required
        self.client.post(reverse("evaluation_decide", args=[e.pk]),
                         {"action": "reject", "reason": "صورة بند نظافة الثلاجة ناقصة"})
        e.refresh_from_db()
        self.assertEqual((e.status, e.returns), ("returned", 1))
        self.assertTrue(any("صورة بند نظافة الثلاجة ناقصة" in t for t in self.notes(self.insp)))
        self.assertEqual(self.notes(self.bm) + self.notes(self.ops), [])
        self.qm.notifications.all().delete()
        self.save_visit()   # the supervisor fixes it → back to the quality manager
        e.refresh_from_db()
        self.assertEqual(e.status, "pending")
        self.assertTrue(any("اتعدّلت" in t for t in self.notes(self.qm)))

    def test_supervisor_cannot_edit_after_approval(self):
        self.save_visit()
        e = self.visit()
        self.approve(e)
        self.client.force_login(self.insp)
        r = self.client.get(reverse("entry") + f"?branch={self.branch.pk}&date={self.date.isoformat()}")
        self.assertRedirects(r, reverse("detail", args=[e.pk]))
        self.save_visit(ra=2)
        e.refresh_from_db()
        self.assertEqual(e.lines.get(item=self.a).rating, 0)

    def test_quality_manager_edit_after_approval_needs_reason_and_syncs_actions(self):
        from ..workflow import sweep
        self.save_visit()
        e = self.visit()
        sweep(now=e.deadline + datetime.timedelta(minutes=1))   # approved automatically: nobody reviewed it
        self.client.force_login(self.qm)
        Profile.objects.filter(user=self.qm).update(all_branches=True)
        self.save_visit(ra=2, rb=2, who=self.qm)
        e.refresh_from_db()
        self.assertEqual(e.lines.get(item=self.a).rating, 0)   # refused without a reason
        self.save_visit(ra=2, rb=2, who=self.qm, edit_reason="البند كان مطابق")
        e.refresh_from_db()
        self.assertEqual(e.status, "closed")   # nothing left to correct
        self.assertTrue(e.changes.filter(details__0__kind="reason").exists())

    def test_auto_approval_after_deadline(self):
        from ..workflow import sweep
        self.save_visit()
        e = self.visit()
        sweep(now=e.deadline + datetime.timedelta(minutes=1))
        e.refresh_from_db()
        self.assertEqual(e.status, "capa")
        self.assertTrue(e.auto_approved)
        self.assertIn("تلقائياً", e.status_label)
        self.assertTrue(any("اتعمدت تلقائياً" in t for t in self.notes(self.bm)))

    # --- the operations side only sees approved visits ---
    def test_unapproved_visit_hidden_from_operations(self):
        self.save_visit()
        e = self.visit()
        self.assertEqual(e.status, "pending")
        for u in (self.bm, self.ops, self.sector):
            self.client.force_login(u)
            self.assertEqual(self.client.get(reverse("detail", args=[e.pk])).status_code, 404, u.username)
            self.assertNotContains(self.client.get(reverse("list")), reverse("detail", args=[e.pk]))
            self.assertNotContains(self.client.get(reverse("approvals")), reverse("detail", args=[e.pk]))
            self.assertEqual(self.client.get(reverse("dashboard")).context["kpi"]["visits"], 0, u.username)
        self.assertEqual(self.notes(self.bm) + self.notes(self.ops) + self.notes(self.sector), [])
        for u in (self.qm, self.insp):
            self.client.force_login(u)
            self.assertEqual(self.client.get(reverse("detail", args=[e.pk])).status_code, 200, u.username)
            self.assertEqual(self.client.get(reverse("dashboard")).context["kpi"]["visits"], 1, u.username)
        self.approve(e)
        self.client.force_login(self.bm)
        self.assertEqual(self.client.get(reverse("detail", args=[e.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard")).context["kpi"]["visits"], 1)

    def test_rejection_never_reaches_operations(self):
        from ..models import ApprovalPolicy
        pol = ApprovalPolicy.get()   # even when the settings send copies to them
        pol.routes = {"submitted": ["branch_managers", "ops", "sector"], "returned": ["branch_managers", "ops", "sector"]}
        pol.save()
        self.save_visit()
        e = self.visit()
        self.client.force_login(self.qm)
        self.client.post(reverse("evaluation_decide", args=[e.pk]), {"action": "reject", "reason": "الصورة مش واضحة"})
        e.refresh_from_db()
        self.assertEqual(e.status, "returned")
        self.save_visit()   # the supervisor fixes it
        self.assertEqual(self.notes(self.bm) + self.notes(self.ops) + self.notes(self.sector), [])
        self.client.force_login(self.bm)
        self.assertEqual(self.client.get(reverse("detail", args=[e.pk])).status_code, 404)

    def test_return_after_auto_approval_hides_it_again(self):
        from ..models import Notification
        from ..workflow import sweep
        self.save_visit()
        e = self.visit()
        sweep(now=e.deadline + datetime.timedelta(minutes=1))
        e.refresh_from_db()
        self.assertEqual(e.status, "capa")
        Notification.objects.all().delete()
        self.client.force_login(self.qm)
        self.client.post(reverse("evaluation_decide", args=[e.pk]), {"action": "reject", "reason": "ناقص صورة"})
        e.refresh_from_db()
        self.assertEqual(e.status, "returned")
        self.assertEqual(self.notes(self.bm) + self.notes(self.ops) + self.notes(self.sector), [])
        self.client.force_login(self.bm)
        self.assertEqual(self.client.get(reverse("detail", args=[e.pk])).status_code, 404)

    def test_no_auto_approval_when_switched_off(self):
        from ..models import ApprovalPolicy
        from ..workflow import sweep
        ApprovalPolicy.objects.create(auto_approve=False)
        self.save_visit()
        e = self.visit()
        sweep(now=e.deadline + datetime.timedelta(minutes=1))
        e.refresh_from_db()
        self.assertEqual(e.status, "pending")
        self.assertTrue(any("خلصت" in t for t in self.notes(self.qm)))

    def test_visit_approval_stage_switched_off(self):
        from ..models import ApprovalPolicy
        ApprovalPolicy.objects.create(visit_approval=False)
        self.save_visit()
        self.assertEqual(self.visit().status, "capa")

    def test_quality_manager_own_visit_is_approved(self):
        Profile.objects.filter(user=self.qm).update(all_branches=True)
        self.save_visit(who=self.qm)
        self.assertEqual(self.visit().status, "capa")


class ApprovalCapaTests(ApprovalSetup):
    """The corrective action part of the cycle: writing it, review, rejection, escalation and automatic acceptance."""

    # --- stages 3–5 ---
    def test_full_cycle(self):
        self.save_visit()
        e = self.visit()
        self.approve(e)
        self.write_capa(e, preventive="")   # incomplete: no preventive action
        e.refresh_from_db()
        self.assertEqual(e.status, "capa")
        self.assertEqual(e.actions.get().cause, "مفيش جدول تنظيف")   # what was typed is kept
        self.write_capa(e)
        e.refresh_from_db()
        self.assertEqual(e.status, "capa_review")
        self.assertTrue(any("كتب الإجراء التصحيحي" in t for t in self.notes(self.ops)))
        self.assertTrue(any("بانتظار مراجعتك" in t for t in self.notes(self.qm)))
        self.client.force_login(self.qm)
        self.client.post(reverse("capa", args=[e.pk]), {"action": "accept"})
        e.refresh_from_db()
        self.assertEqual(e.status, "closed")
        for u in (self.bm, self.ops, self.sector):
            self.assertTrue(any("اتقفلت" in t for t in self.notes(u)), u)
        # the after-fix photo is served to people who may see the branch
        p = e.actions.get().photos.first()
        self.assertEqual(self.client.get(p.image.url).status_code, 200)

    def test_capa_reject_twice_escalates_to_sector(self):
        self.save_visit()
        e = self.visit()
        self.approve(e)
        a = e.actions.get()
        for n in (1, 2):
            self.write_capa(e)
            self.client.force_login(self.qm)
            self.client.post(reverse("capa", args=[e.pk]),
                             {"action": "reject", f"bad_{a.pk}": "1", f"why_{a.pk}": "الإجراء الوقائي غير واضح"})
            e.refresh_from_db()
            self.assertEqual((e.status, e.capa_rejects), ("capa_returned", n))
        a.refresh_from_db()
        self.assertEqual((a.review, a.review_note), ("rejected", "الإجراء الوقائي غير واضح"))
        self.assertTrue(any("اترفض" in t for t in self.notes(self.bm)))
        self.assertTrue(any("تصعيد" in t and "2 مرات" in t for t in self.notes(self.sector)))

    def test_reject_needs_reason_per_item(self):
        self.save_visit()
        e = self.visit()
        self.approve(e)
        self.write_capa(e)
        a = e.actions.get()
        self.client.force_login(self.qm)
        self.client.post(reverse("capa", args=[e.pk]), {"action": "reject", f"bad_{a.pk}": "1"})
        e.refresh_from_db()
        self.assertEqual(e.status, "capa_review")

    def test_others_cannot_write_or_review(self):
        from ..models import ApprovalPolicy
        ApprovalPolicy.get("quality")
        ApprovalPolicy.objects.filter(kind="quality").update(step_in=False)   # else operations may step in
        self.save_visit()
        e = self.visit()
        self.approve(e)
        self.client.force_login(self.ops)
        self.assertEqual(self.client.post(reverse("capa", args=[e.pk]), {"action": "submit"}).status_code, 403)
        self.write_capa(e)
        self.client.force_login(self.bm)
        self.assertEqual(self.client.post(reverse("capa", args=[e.pk]), {"action": "accept"}).status_code, 403)

    def test_escalation_steps(self):
        from ..workflow import add_hours, sweep
        self.save_visit()
        e = self.visit()
        self.approve(e)
        e.refresh_from_db()
        for u in (self.bm, self.ops, self.sector):
            u.notifications.all().delete()
        sweep(now=add_hours(e.approved_at, 25))
        self.assertTrue(any("تذكير" in t for t in self.notes(self.bm)))
        self.assertTrue(any("نسخة" in t for t in self.notes(self.ops)))
        sweep(now=add_hours(e.approved_at, 49))
        self.assertTrue(any("تصعيد" in t for t in self.notes(self.ops)))
        self.assertEqual(self.notes(self.sector), [])
        sweep(now=add_hours(e.approved_at, 73))
        self.assertTrue(any("تصعيد" in t for t in self.notes(self.sector)))
        sweep(now=add_hours(e.approved_at, 100))   # each step once
        self.assertEqual(sum("تصعيد" in t for t in self.notes(self.sector)), 1)

    def test_auto_accept_after_review_deadline(self):
        from ..workflow import sweep
        self.save_visit()
        e = self.visit()
        self.approve(e)
        self.write_capa(e)
        e.refresh_from_db()
        sweep(now=e.deadline + datetime.timedelta(minutes=1))
        e.refresh_from_db()
        self.assertEqual(e.status, "closed")
        self.assertTrue(e.capa_auto)

    def test_recurring_problem_needs_new_preventive_and_escalates(self):
        earlier = self.date - datetime.timedelta(days=7)
        self.save_visit(date=earlier)
        first = Evaluation.objects.get(date=earlier)
        self.approve(first)
        self.write_capa(first)
        self.ops.notifications.all().delete()
        self.save_visit()
        e = self.visit()
        self.approve(e)
        self.assertTrue(any("مشاكل متكررة" in t for t in self.notes(self.ops)))
        self.write_capa(e)   # same preventive action as last time
        e.refresh_from_db()
        self.assertEqual(e.status, "capa")
        self.write_capa(e, preventive="تعيين مسؤول ثابت للثلاجة ومراجعة يومية من مدير الفرع")
        e.refresh_from_db()
        self.assertEqual(e.status, "capa_review")
