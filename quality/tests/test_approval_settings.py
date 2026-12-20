"""Approval settings and pages, operations' review and substitutes."""
import datetime

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from ..models import (
    Branch,
    Evaluation,
)
from .helpers import (  # noqa: F401  (run before / after this file's tests)
    ApprovalSetup,
    _jpeg,
    legacy,
    make_item,
    setUpModule,
    tearDownModule,
)
from .test_approval import ApprovalTests


class ApprovalSettingsTests(ApprovalSetup):
    """Working hours, the approval settings page, the follow-up pages and each report's own settings."""

    # --- settings, hours, pages ---
    def test_working_hours_skip_friday_and_saturday(self):
        from ..workflow import add_hours, policy
        thursday = timezone.make_aware(datetime.datetime(2026, 12, 3, 18, 0))
        self.assertEqual(add_hours(thursday, 12, policy()).date(), datetime.date(2026, 12, 6))   # Sunday
        pol = policy()
        pol.working_days = False
        self.assertEqual(add_hours(thursday, 12, pol).date(), datetime.date(2026, 12, 4))

    def test_settings_page(self):
        from ..models import ApprovalPolicy
        self.client.force_login(self.insp)
        self.assertEqual(self.client.get(reverse("approval_settings")).status_code, 403)
        self.client.force_login(self.qm)
        self.assertContains(self.client.get(reverse("approval_settings")), "مدة الاعتماد")
        data = {f: getattr(ApprovalPolicy(), f) for f in ApprovalPolicy.HOURS}
        data.update({"approve_hours": 6, "visit_approval": "on", "capa": "on", "capa_review": "on",
                     "require_photo": "on", "auto_approve": "on", "auto_accept": "on", "working_days": "on",
                     "sector_rejects": 2})
        self.client.post(reverse("approval_settings"), data)
        self.assertEqual(ApprovalPolicy.get().approve_hours, 6)
        self.assertEqual(len(ApprovalPolicy.get().steps()), 3)   # no routing part sent: steps kept
        data.update({"approve_hours": 0})   # out of range
        self.client.post(reverse("approval_settings"), data)
        self.assertEqual(ApprovalPolicy.get().approve_hours, 6)

    def test_follow_up_page(self):
        self.save_visit()
        self.client.force_login(self.qm)
        r = self.client.get(reverse("approvals"))
        self.assertContains(r, "البستان")
        self.assertContains(r, "بانتظار اعتماد مدير الجودة")
        self.client.force_login(self.bm)
        self.assertNotContains(self.client.get(reverse("approvals")), "مطلوب منك <span class=\"badge num\">1")

    def test_maintenance_reports_stay_out(self):
        self.client.force_login(self.insp)
        m = make_item("تكييف", "1", "صيانة", 9)
        m.kind = "maintenance"
        m.save()
        self.client.post(reverse("entry"), {"report": "maintenance", "branch": self.branch.pk,
                                            "date": self.date.isoformat(), f"item_{m.pk}": "0",
                                            f"note_{m.pk}": "عطلان"})
        e = Evaluation.objects.get(kind="maintenance")
        self.assertEqual(e.status, "")

    def test_capa_photo_optional_unless_required(self):
        from ..models import ApprovalPolicy
        self.save_visit()
        e = self.visit()
        self.approve(e)
        pol = ApprovalPolicy.get()
        pol.capa_photo = True
        pol.save()
        self.write_capa(e, photo=False)
        e.refresh_from_db()
        self.assertEqual(e.status, "capa")   # required: refused without the after-fix photo
        pol.capa_photo = False
        pol.save()
        self.write_capa(e, photo=False)
        e.refresh_from_db()
        self.assertEqual(e.status, "capa_review")   # optional by default

    def test_month_numbers_for_quality_manager_only(self):
        self.save_visit()
        for u in (self.bm, self.ops, self.sector):
            self.client.force_login(u)
            self.assertNotContains(self.client.get(reverse("approvals")), "أرقام الشهر")
        self.client.force_login(self.qm)
        self.assertContains(self.client.get(reverse("approvals")), "أرقام الشهر")

    def test_team_map_for_quality_manager_and_admin_only(self):
        for u in (self.ops, self.sector):
            self.client.force_login(u)
            self.assertEqual(self.client.get(reverse("live_map")).status_code, 403)
            self.assertEqual(self.client.get(reverse("live_data")).status_code, 403)
            self.assertNotContains(self.client.get(reverse("team")), reverse("live_map"))
        self.client.force_login(self.qm)
        self.assertEqual(self.client.get(reverse("live_map")).status_code, 200)
        self.assertContains(self.client.get(reverse("team")), reverse("live_map"))

    # --- routing set from «إعدادات الاعتماد» ---
    def test_copies_follow_the_routes(self):
        from ..models import ApprovalPolicy
        pol = ApprovalPolicy.get()
        pol.routes = {"approved": ["sector"]}
        pol.save()
        self.save_visit()
        self.approve(self.visit())
        self.assertTrue(any("مطلوب إجراء تصحيحي" in t for t in self.notes(self.bm)))   # who acts: always
        self.assertEqual(self.notes(self.ops), [])
        self.assertTrue(any("اتعمدت" in t for t in self.notes(self.sector)))

    def test_approver_jobs_chosen_in_settings(self):
        from ..models import Role
        from ..permissions import forget_roles
        Role.objects.create(code="qa_lead", name="رئيس قسم الجودة",
                            caps=legacy(["view_all"], "qa_lead") + ["report.quality.approve"],
                            parent=Role.objects.get(code="admin"))
        qm = Role.objects.get(code="quality_manager")
        qm.caps = [c for c in qm.caps if c != "report.quality.approve"]   # «يعتمد» moved from the QM to the lead
        qm.save()
        forget_roles()
        lead = self.user("lead", "qa_lead")
        self.save_visit()
        e = self.visit()
        self.assertTrue(any("بانتظار اعتمادك" in t for t in self.notes(lead)))
        self.assertEqual(self.notes(self.qm), [])
        self.client.force_login(self.qm)
        self.assertEqual(self.client.post(reverse("evaluation_decide", args=[e.pk]),
                                          {"action": "approve"}).status_code, 403)
        self.client.force_login(lead)
        self.client.post(reverse("evaluation_decide", args=[e.pk]), {"action": "approve"})
        e.refresh_from_db()
        self.assertEqual(e.status, "capa")

    def test_custom_escalation_steps(self):
        from ..models import ApprovalPolicy
        from ..workflow import add_hours, sweep
        pol = ApprovalPolicy.get()
        pol.escalations = [{"hours": 6, "to": ["sector", "role:quality_manager"]}]
        pol.save()
        self.save_visit()
        e = self.visit()
        self.approve(e)
        e.refresh_from_db()
        for u in (self.bm, self.ops, self.sector, self.qm):
            u.notifications.all().delete()
        sweep(now=add_hours(e.approved_at, 5))
        self.assertEqual(self.notes(self.sector), [])
        sweep(now=add_hours(e.approved_at, 7))
        self.assertTrue(any("تصعيد" in t for t in self.notes(self.sector)))
        self.assertTrue(any("تصعيد" in t for t in self.notes(self.qm)))
        self.assertEqual(self.notes(self.ops), [])
        sweep(now=add_hours(e.approved_at, 100))
        self.assertEqual(sum("تصعيد" in t for t in self.notes(self.sector)), 1)

    def test_settings_page_saves_routing(self):
        from ..models import ApprovalPolicy
        self.client.force_login(self.qm)
        r = self.client.get(reverse("approval_settings"))
        self.assertContains(r, "مين يوصله إيه")
        self.assertContains(r, "مدير قطاع التشغيل")   # jobs of the chart can be chosen
        data = {f: getattr(ApprovalPolicy(), f) for f in ApprovalPolicy.HOURS}
        data.update({"visit_approval": "on", "capa": "on", "capa_review": "on", "auto_approve": "on",
                     "auto_accept": "on", "working_days": "on", "sector_rejects": 3, "routing": "1",
                     "route_closed": ["author", "role:ops"],
                     "esc_hours_0": "30", "esc_to_0": ["ops"], "esc_hours_1": "10", "esc_to_1": ["branch_managers"],
                     "rejects_to": ["ops"]})
        self.client.post(reverse("approval_settings"), data)
        pol = ApprovalPolicy.get()
        self.assertContains(r, "بيعتمد ويراجع الإجراء التصحيحي")   # who approves: shown, set from the jobs
        self.assertEqual(pol.routes["closed"], ["author", "role:ops"])
        self.assertEqual(pol.routes["approved"], [])   # nothing ticked = nobody gets a copy
        self.assertEqual([s["hours"] for s in pol.steps()], [10, 30])
        self.assertEqual((pol.sector_rejects, pol.rejects_to), (3, ["ops"]))
        data.update({"esc_hours_1": "30"})   # two steps at the same time
        self.client.post(reverse("approval_settings"), data)
        self.assertEqual([s["hours"] for s in ApprovalPolicy.get().steps()], [10, 30])


    # --- maintenance reports and branch visits, once switched on ---
    def test_maintenance_goes_through_approval_when_switched_on(self):
        from ..models import ApprovalPolicy
        pol = ApprovalPolicy.get("maintenance")
        self.assertFalse(pol.enabled)   # off until switched on
        pol.enabled, pol.require_photo = True, False
        pol.save()
        m = make_item("التكييف شغال", "10", "تكييف", 9)
        m.kind = "maintenance"
        m.save()
        self.client.force_login(self.insp)
        self.client.post(reverse("entry"), {"report": "maintenance", "branch": self.branch.pk,
                                            "date": self.date.isoformat(), f"item_{m.pk}": "0",
                                            f"note_{m.pk}": "عطلان"})
        e = Evaluation.objects.get(kind="maintenance")
        self.assertEqual(e.status, "pending")
        self.assertTrue(any("بانتظار اعتمادك" in t and "تقرير صيانة" in t for t in self.notes(self.qm)))
        self.approve(e)
        e.refresh_from_db()
        self.assertEqual(e.status, "capa")
        self.assertTrue(any("مطلوب إجراء تصحيحي" in t for t in self.notes(self.bm)))
        self.write_capa(e)
        e.refresh_from_db()
        self.assertEqual(e.status, "capa_review")
        self.client.force_login(self.insp)
        r = self.client.get(reverse("approval_settings") + "?report=maintenance")
        self.assertEqual(r.status_code, 403)
        self.client.force_login(self.qm)
        self.assertContains(self.client.get(reverse("approvals")), "تقرير صيانة")

    def test_branch_visit_approved_by_the_authors_manager(self):
        from ..models import ApprovalPolicy
        pol = ApprovalPolicy.get("visit")
        pol.enabled, pol.require_photo = True, False
        pol.save()
        v = make_item("الفرع نضيف", "10", "عام", 9)
        v.kind = "visit"
        v.save()
        self.client.force_login(self.bm)
        self.client.post(reverse("entry"), {"report": "visit", "branch": self.branch.pk,
                                            "date": self.date.isoformat(), f"item_{v.pk}": "1",
                                            f"note_{v.pk}": "محتاج تنظيف"})
        e = Evaluation.objects.get(kind="visit")
        self.assertEqual(e.status, "pending")
        self.assertTrue(any("بانتظار اعتمادك" in t for t in self.notes(self.ops)))   # the manager above
        self.assertEqual(self.notes(self.qm), [])
        self.client.force_login(self.qm)
        self.assertEqual(self.client.post(reverse("evaluation_decide", args=[e.pk]),
                                          {"action": "approve"}).status_code, 403)
        self.client.force_login(self.ops)
        self.client.post(reverse("evaluation_decide", args=[e.pk]), {"action": "approve"})
        e.refresh_from_db()
        self.assertEqual((e.status, e.approved_by), ("capa", self.ops))

    def test_settings_are_per_report(self):
        from ..models import ApprovalPolicy
        self.client.force_login(self.qm)
        r = self.client.get(reverse("approval_settings") + "?report=visit")
        self.assertContains(r, "مديرين صاحب الزيارة")
        data = {f: getattr(ApprovalPolicy(), f) for f in ApprovalPolicy.HOURS}
        data.update({"report": "visit", "enabled": "on", "visit_approval": "on", "approve_hours": 5,
                     "sector_rejects": 2})
        self.client.post(reverse("approval_settings"), data)
        self.assertTrue(ApprovalPolicy.get("visit").enabled)
        self.assertEqual(ApprovalPolicy.get("visit").approve_hours, 5)
        self.assertEqual(ApprovalPolicy.get("quality").approve_hours, 12)


class OpsApprovalAndSubstituteTests(TestCase):
    """Operations approve the corrective action before the quality manager (switched on in the settings); someone
    stands in for an absent person between two dates («البديل»); a manager above does the step of the job under
    theirs («step_in»)."""

    setUp_base = ApprovalTests.setUp
    user = ApprovalTests.user
    save_visit = ApprovalTests.save_visit
    notes = ApprovalTests.notes
    visit = ApprovalTests.visit
    approve = ApprovalTests.approve
    write_capa = ApprovalTests.write_capa

    def setUp(self):
        from ..models import ApprovalPolicy
        self.setUp_base()
        pol = ApprovalPolicy.get("quality")
        pol.ops_review = True
        pol.save()

    def in_capa(self):
        self.save_visit()
        e = self.visit()
        self.approve(e)
        e.refresh_from_db()
        return e

    def ops_post(self, e, data, who=None):
        self.client.force_login(who or self.ops)
        return self.client.post(reverse("capa", args=[e.pk]), data)

    # --- operations stage ---
    def test_action_goes_to_operations_then_quality_manager(self):
        e = self.in_capa()
        self.write_capa(e)
        e.refresh_from_db()
        self.assertEqual(e.status, "capa_ops")
        self.assertTrue(any("بانتظار اعتمادك" in t for t in self.notes(self.ops)))
        self.assertFalse(any("مراجعتك" in t for t in self.notes(self.qm)))   # not the QM's turn yet
        self.client.force_login(self.qm)
        self.assertEqual(self.client.post(reverse("capa", args=[e.pk]), {"action": "accept"}).status_code, 403)
        self.ops_post(e, {"action": "accept"})
        e.refresh_from_db()
        self.assertEqual(e.status, "capa_review")
        self.assertTrue(any("التشغيل" in t and "مراجعتك" in t for t in self.notes(self.qm)))
        self.assertTrue(e.changes.filter(details__0__new="ops_approved").exists())

    def test_operations_send_items_back_to_branch_manager(self):
        e = self.in_capa()
        self.write_capa(e)
        e.refresh_from_db()
        a = e.actions.get()
        self.ops_post(e, {"action": "reject", f"bad_{a.pk}": "1", f"why_{a.pk}": ""})
        e.refresh_from_db()
        self.assertEqual(e.status, "capa_ops")   # a reason is required
        self.ops_post(e, {"action": "reject", f"bad_{a.pk}": "1", f"why_{a.pk}": "مين المسؤول بالاسم؟"})
        e.refresh_from_db()
        self.assertEqual((e.status, e.capa_rejects), ("capa_returned", 1))   # counts as a rejection
        self.assertTrue(any("اترفض من التشغيل" in t for t in self.notes(self.bm)))
        self.write_capa(e, preventive="جدول تنظيف يومي موقّع ومسؤول بالاسم")
        e.refresh_from_db()
        self.assertEqual(e.status, "capa_ops")   # back through operations

    def test_operations_time_runs_out(self):
        from .. import workflow
        from ..models import ApprovalPolicy
        e = self.in_capa()
        self.write_capa(e)
        late = timezone.now() + datetime.timedelta(days=30)
        workflow.sweep(now=late)
        e.refresh_from_db()
        self.assertEqual(e.status, "capa_review")   # passed on to the QM by default
        self.assertTrue(e.changes.filter(details__0__new="ops_auto").exists())
        ApprovalPolicy.objects.filter(kind="quality").update(ops_auto_pass=False)
        e2_date = self.date - datetime.timedelta(days=1)
        self.save_visit(date=e2_date)
        e2 = Evaluation.objects.get(date=e2_date)
        # on another branch of the branch manager's: on the same one the newer visit would close it
        other = Branch.objects.create(name="فرع تاني")
        self.bm.profile.branches.add(other)
        Evaluation.objects.filter(pk=e2.pk).update(branch=other)
        self.approve(e2)
        e2.refresh_from_db()
        self.write_capa(e2)
        workflow.sweep(now=late)
        e2.refresh_from_db()
        self.assertEqual(e2.status, "capa_ops")   # waits for operations
        self.assertTrue(e2.overdue_sent)

    def test_disputes_only_skip_operations(self):
        e = self.in_capa()
        a = e.actions.get()
        self.client.force_login(self.bm)
        self.client.post(reverse("capa", args=[e.pk]), {
            "action": "submit", f"dispute_set_{a.pk}": "1", f"dispute_{a.pk}": "1",
            f"dispute_reason_{a.pk}": "الثلاجة كانت في الصيانة", f"dispute_rating_{a.pk}": "2"})
        e.refresh_from_db()
        self.assertEqual(e.status, "capa_review")   # nothing for operations to approve

    def test_settings_page_switches_it_and_picks_who(self):
        admin = User.objects.create_superuser("adm", password="x")
        self.client.force_login(admin)
        page = self.client.get(reverse("approval_settings"))
        self.assertContains(page, 'name="ops_reviewers"')
        self.assertContains(page, "اعتماد التشغيل")

    # --- substitutes ---
    def test_substitute_approves_for_quality_manager_within_dates(self):
        from ..models import Delegation
        insp2 = self.user("insp2", "inspector", [self.branch])
        today = timezone.localdate()
        d = Delegation.objects.create(absent=self.qm, substitute=self.insp, start=today, end=today)
        self.save_visit(who=insp2)
        e = self.visit()
        self.assertTrue(any("نيابة عن qm" in t for t in self.notes(self.insp)))   # gets the QM's notification
        self.client.force_login(self.insp)
        self.client.post(reverse("evaluation_decide", args=[e.pk]), {"action": "approve"})
        e.refresh_from_db()
        self.assertEqual((e.status, e.approved_by), ("capa", self.insp))
        log = e.changes.filter(details__0__new="approved").get()
        self.assertIn("نيابة عن qm", log.user_label)
        d.end = today - datetime.timedelta(days=1)
        d.start = d.end
        d.save()
        e.status = "pending"
        e.save()
        self.assertEqual(self.client.post(reverse("evaluation_decide", args=[e.pk]),
                                          {"action": "approve"}).status_code, 403)   # outside the dates

    def test_substitute_never_approves_own_visit(self):
        from ..models import Delegation
        today = timezone.localdate()
        Delegation.objects.create(absent=self.qm, substitute=self.insp, start=today, end=today)
        self.save_visit()   # the substitute's own visit
        e = self.visit()
        self.assertEqual(e.status, "pending")   # not approved with the save
        self.client.force_login(self.insp)
        self.assertEqual(self.client.post(reverse("evaluation_decide", args=[e.pk]),
                                          {"action": "approve"}).status_code, 403)

    def test_substitutes_page(self):
        from ..models import Delegation, Profile, Role
        admin = User.objects.create_superuser("adm", password="x")
        self.client.force_login(admin)
        url = reverse("substitutes")
        today = timezone.localdate()
        self.client.post(url, {"absent": self.bm.pk, "substitute": self.ops.pk, "start": today.isoformat(),
                               "end": (today - datetime.timedelta(days=1)).isoformat()})
        self.assertFalse(Delegation.objects.exists())   # end before start
        self.client.post(url, {"absent": self.bm.pk, "substitute": self.ops.pk, "start": today.isoformat(),
                               "end": today.isoformat(), "note": "أجازة"})
        d = Delegation.objects.get()
        self.assertEqual((d.absent, d.substitute), (self.bm, self.ops))
        self.assertContains(self.client.get(reverse("user_edit", args=[self.bm.pk])), "البديل وقت الغياب")
        self.client.post(url, {"delete": d.pk})
        self.assertFalse(Delegation.objects.exists())
        # without the permission: no page
        self.client.force_login(self.bm)
        self.assertEqual(self.client.get(url).status_code, 403)
        # with it, an operations manager sets substitutes for the people under them only
        Profile.objects.filter(user=self.ops).update(caps=[*Role.objects.get(code=self.ops.profile.role).caps,
                                                           "substitutes.view", "substitutes.edit"])
        self.client.force_login(User.objects.get(pk=self.ops.pk))
        r = self.client.get(url)
        self.assertIn(self.bm, r.context["people"])
        self.assertNotIn(self.qm, r.context["people"])
        self.client.post(url, {"absent": self.qm.pk, "substitute": self.bm.pk, "start": today.isoformat(),
                               "end": today.isoformat()})
        self.assertFalse(Delegation.objects.exists())   # not on their team
        self.client.post(url, {"absent": self.bm.pk, "substitute": self.ops.pk, "start": today.isoformat(),
                               "end": today.isoformat()})
        self.assertTrue(Delegation.objects.filter(absent=self.bm, substitute=self.ops).exists())

    def test_permission_table_in_sections(self):
        from ..permissions import cap_matrix
        groups = cap_matrix(set(), set())["groups"]
        keys = [g["key"] for g in groups]
        self.assertEqual(keys[:2], ["reports", "quality"])
        complaints = next(g for g in groups if g["key"] == "complaints")
        self.assertIn("complaint_feedback", [r["code"] for r in complaints["rows"]])
        people = next(g for g in groups if g["key"] == "people")
        self.assertIn("substitutes", [r["code"] for r in people["rows"]])
        # every part of the system is in one section, once
        codes = [r["code"] for g in groups for r in g["rows"]]
        self.assertEqual(len(codes), len(set(codes)))

    # --- a manager above steps in ---
    def test_operations_manager_writes_action_for_branch_manager(self):
        from ..models import ApprovalPolicy
        e = self.in_capa()
        self.client.force_login(self.ops)
        self.assertNotContains(self.client.get(reverse("capa", args=[e.pk])), "dispute_set_")   # can't object
        a = e.actions.get()
        self.client.post(reverse("capa", args=[e.pk]), {
            "action": "submit", f"cause_{a.pk}": "س", f"immediate_{a.pk}": "ف", f"preventive_{a.pk}": "و",
            f"owner_{a.pk}": "م", f"due_{a.pk}": self.date.isoformat(), f"aphoto_{a.pk}": _jpeg()})
        e.refresh_from_db()
        self.assertEqual(e.status, "capa_review")   # operations wrote it: their own approval isn't asked
        self.assertTrue(e.changes.filter(user_label__contains="نيابة عن مدير الفرع").exists())
        ApprovalPolicy.objects.filter(kind="quality").update(step_in=False)
        e2_date = self.date - datetime.timedelta(days=1)
        self.save_visit(date=e2_date)
        e2 = Evaluation.objects.get(date=e2_date)
        self.approve(e2)
        self.client.force_login(self.ops)
        self.assertEqual(self.client.post(reverse("capa", args=[e2.pk]), {"action": "submit"}).status_code, 403)
