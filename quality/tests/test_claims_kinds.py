"""Claims («البلاغات»): the steps of each kind (ClaimPolicy), staff claims for human resources and who sees them, claims
sent together, and their tabs on «الاعتماد»."""
from django.urls import reverse
from django.utils import timezone

from .. import claims
from ..models import Claim, ClaimBatch, ClaimPolicy, ClaimSettings, ClaimStaffProblem, ClaimUrgency, Department, Role
from .helpers import _jpeg, setUpModule, tearDownModule  # noqa: F401
from .test_operations_claims import OperationsSetup


class KindsSetup(OperationsSetup):
    """OperationsSetup, with human resources; the operations manager approves every kind."""

    def setUp(self):
        super().setUp()
        self.hr_dept = Department.objects.create(name="الموارد البشرية")
        Role.objects.create(code="hr", name="hr", department=self.hr_dept, caps=["claim.view", "claim_work.edit"],
                            parent=Role.objects.get(code="admin"))
        self.allow("hr", "claim.view")   # reads the jobs again
        self.hr = self.user("hr1", "hr", [self.store_branch])
        ClaimSettings.objects.update(hr_department=self.hr_dept)
        self.normal = ClaimUrgency.objects.get(name="عادي")
        self.shortage = ClaimStaffProblem.objects.get(name="نقص عدد")

    def policy(self, kind, **values):
        ClaimPolicy.objects.filter(kind=kind).update(**values)

    def staff_data(self, n="0", **data):
        return {f"p{n}-{k}": v for k, v in {"kind": "staff", "staff_type": self.shortage.pk, "job": "شيف", "count": "2",
                "shift": "المسائي", "problem": "الشيفت ناقص", "urgency": self.normal.pk, **data}.items()}

    def fault_data(self, n="1", **data):
        return {f"p{n}-{k}": v for k, v in {"kind": "maintenance", "equipment": "فرن", "problem": "بيفصل",
                                             "urgency": self.normal.pk, **data}.items()}

    def send(self, rows, **data):
        self.client.force_login(self.bm)
        return self.client.post(reverse("claim_new"), {"branch": self.branch.pk, "row": rows, **data})

    def make_staff(self):
        self.send(["0"], **self.staff_data())
        return Claim.objects.get(kind="staff")

    def sees(self, user, claim):
        return claims.visible(user).filter(pk=claim.pk).exists()


class PolicyTests(KindsSetup):
    def test_a_fault_waits_for_approval_then_goes_to_maintenance(self):
        c = self.make_claim(urgency=None)
        self.assertEqual(c.state, "approve")
        self.assertEqual(self.notes(self.maint), [])
        self.assertIn("مستني موافقتك", self.notes(self.ops)[0])
        self.act(c, self.maint, do="work", state="fixed")
        self.assertEqual(c.state, "approve")   # not theirs yet
        self.act(c, self.ops, do="route")
        self.assertEqual((c.state, c.dept, claims.workable(self.maint).get()), ("new", None, c))
        self.assertIn("ثلاجة العرض", self.notes(self.maint)[0])

    def test_an_urgent_fault_doesnt_wait_and_the_approver_is_told(self):
        c = self.make_claim()
        self.assertEqual(c.state, "new")
        self.assertIn("من غير ما يستنى الاعتماد", self.notes(self.ops)[0])
        self.policy("maintenance", urgent_skips=False)
        self.assertEqual(self.make_claim().state, "approve")

    def test_the_approval_can_be_switched_off_for_one_kind(self):
        self.policy("maintenance", approve=False)
        self.assertEqual(self.make_claim(urgency=None).state, "new")
        self.assertEqual(self.notes(self.ops), [])
        self.assertEqual(self.make_ops().state, "approve")

    def test_a_kind_can_be_left_to_some_jobs(self):
        self.allow("sector")
        self.policy("maintenance", jobs=["sector"])
        c = self.make_claim(urgency=None)
        self.assertEqual(claims.approvers(c), [self.sector])
        self.act(c, self.ops, do="route")
        self.assertEqual(c.state, "approve")
        self.assertEqual(len(claims.approvers(self.make_ops())), 2)

    def test_a_photo_after_and_closing_without_the_branch(self):
        self.policy("maintenance", photo_after=True, branch_confirms=False)
        c = self.make_claim()
        self.act(c, self.maint, do="work", state="fixed")
        self.assertEqual(c.state, "new")
        self.act(c, self.maint, do="work", state="fixed", photos=_jpeg())
        self.assertEqual(c.state, "closed")
        self.assertIsNotNone(c.closed_at)
        self.assertIn("اتقفل", self.notes(self.bm)[0])

    def test_its_settings_page(self):
        self.client.force_login(self.qm)
        url = reverse("claim_policy", args=["maintenance"])
        self.assertContains(self.client.get(url), "العاجل يعدّي من غير اعتماد")
        self.client.post(url, {"approve_hours": 6, "escalate_hours": 7, "approve": "on", "jobs": ["ops"]})
        pol = ClaimPolicy.get("maintenance")
        self.assertEqual((pol.approve, pol.urgent_skips, pol.approve_hours, pol.escalate_hours, pol.jobs, pol.branch_confirms),
                         (True, False, 6, 7, ["ops"], False))
        self.assertNotContains(self.client.get(reverse("claim_policy", args=["operations"])), 'name="approve"')
        self.assertEqual(self.client.get(reverse("claim_policy", args=["x"])).status_code, 404)
        self.assertContains(self.client.get(reverse("approval_settings")), url)
        self.client.force_login(self.bm)
        self.assertEqual(self.client.get(url).status_code, 403)


class StaffTests(KindsSetup):
    def test_from_the_branch_to_human_resources(self):
        c = self.make_staff()
        self.assertEqual((c.equipment, c.staff_count, c.staff_shift, c.state), ("نقص عدد: شيف", 2, "المسائي", "approve"))
        self.act(c, self.ops, do="route")
        self.assertEqual((c.state, c.dept), ("new", self.hr_dept))
        self.assertIn("نقص عدد: شيف", self.notes(self.hr)[0])
        due = timezone.localdate().isoformat()
        self.act(c, self.hr, do="work", state="parts", due=due)
        self.assertEqual(c.state_label, "مستني تعيين")
        self.act(c, self.hr, do="work", state="fixed")
        self.act(c, self.bm, do="confirm")
        self.assertEqual(c.state, "closed")

    def test_only_the_people_concerned_see_it(self):
        c = self.make_staff()
        for user, sees in ((self.bm, True), (self.ops, True), (self.hr, False), (self.qm, False), (self.insp, False),
                           (self.maint, False), (self.sector, False), (self.user("root", "admin"), True)):
            self.assertEqual(self.sees(user, c), sees, user)
        claims.route(c, self.ops, self.hr_dept)
        self.assertTrue(self.sees(self.hr, c))
        self.assertFalse(self.sees(self.maint, c))
        self.client.force_login(self.qm)
        self.assertEqual(self.client.get(reverse("claim_detail", args=[c.pk])).status_code, 404)

    def test_someone_above_the_departments_doesnt_answer_it(self):
        Role.objects.create(code="board", name="board", caps=["claim.view", "claim_work.edit", "view_all"])
        self.allow("board", "claim.view")
        boss = self.user("boss", "board")
        c = self.make_staff()
        claims.route(c, self.ops, self.hr_dept)
        self.assertFalse(claims.workable(boss).exists() or self.sees(boss, c))

    def test_a_key_of_no_one_doesnt_give_it(self):
        from ..api_more import data_claims
        from ..models import Branch
        self.make_staff()
        self.assertEqual(data_claims(Branch.objects.all())["count"], 0)

    def test_it_never_moves_a_score(self):
        c = self.make_staff()
        claims.route(c, self.ops, self.hr_dept)
        self.assertFalse(claims.waits_for_quality(c))
        self.assertEqual(claims.covering(self.branch, "quality", timezone.now()), [])

    def test_given_back_it_may_go_somewhere_else(self):
        c = self.make_staff()
        self.act(c, self.ops, do="route")
        self.act(c, self.hr, do="give_back", reason="دي مشتريات")
        self.assertEqual((c.state, c.dept), ("approve", None))
        self.assertEqual(set(claims.departments_for(c)), {self.hr_dept, self.store, self.buying})
        self.act(c, self.ops, do="route", dept=self.buying.pk)
        self.assertEqual(c.dept, self.buying)

    def test_it_isnt_offered_before_the_department_is_chosen(self):
        ClaimSettings.objects.update(hr_department=None)
        self.assertRedirects(self.send(["0"], **self.staff_data()), reverse("claims"))
        self.assertFalse(Claim.objects.exists())

    def test_what_is_missing(self):
        r = self.send(["0"], **self.staff_data(job="", staff_type="", count="كتير"))
        for text in ("اكتب الوظيفة", "اختار نوع المشكلة", "العدد المطلوب"):
            self.assertContains(r, text)


class BatchTests(KindsSetup):
    def make_batch(self):
        """A staff problem, a fault and an operations problem, sent together."""
        self.send(["0", "1", "5"], **self.staff_data(), **self.fault_data(),
                  **{"p5-kind": "operations", "p5-equipment": "نقص عيش", "p5-problem": "من امبارح",
                     "p5-urgency": self.normal.pk, "p5-photos": _jpeg()})
        return ClaimBatch.objects.get()

    def by_kind(self, batch):
        return {c.kind: c for c in batch.claims.all()}

    def test_several_problems_go_at_once_with_one_alert(self):
        batch = self.make_batch()
        rows = self.by_kind(batch)
        self.assertEqual(set(rows), {"staff", "maintenance", "operations"})
        self.assertEqual([rows[k].photos.count() for k in ("staff", "maintenance", "operations")], [0, 0, 1])
        self.assertEqual(len(self.notes(self.ops)), 1)
        self.assertIn("نقص عدد: شيف", self.notes(self.ops)[0])

    def test_one_problem_is_an_ordinary_claim(self):
        self.send(["3"], **self.fault_data("3"))
        self.assertIsNone(Claim.objects.get().batch)

    def test_nothing_is_sent_when_one_is_missing_something(self):
        r = self.send(["0", "1"], **self.staff_data(), **self.fault_data(problem=""))
        self.assertContains(r, "اكتب المشكلة")
        self.assertContains(r, 'value="فرن"')   # what was written stays
        self.assertFalse(Claim.objects.exists() or ClaimBatch.objects.exists())

    def test_the_most_at_once_comes_from_the_settings(self):
        ClaimSettings.objects.update(max_problems=1)
        self.assertContains(self.send(["0", "1"], **self.staff_data(), **self.fault_data()), "أقصى عدد مشاكل")
        self.assertFalse(Claim.objects.exists())

    def test_approving_some_of_them(self):
        batch = self.make_batch()
        rows = self.by_kind(batch)
        self.client.force_login(self.ops)
        url = reverse("claim_batch_act", args=[batch.pk])
        self.client.post(url, {"do": "route", "claims": [rows["staff"].pk, rows["operations"].pk]})
        rows = self.by_kind(batch)
        self.assertEqual({k: c.state for k, c in rows.items()},
                         {"staff": "new", "maintenance": "approve", "operations": "approve"})   # no department picked
        self.client.post(url, {"do": "refuse", "claims": [rows["maintenance"].pk]})
        self.assertEqual(self.by_kind(batch)["maintenance"].state, "approve")   # a reason is needed
        self.client.post(url, {"do": "refuse", "claims": [rows["maintenance"].pk], "reason": "اتصلح"})
        self.client.post(url, {"do": "route", "claims": [rows["operations"].pk],
                               f"dept_{rows['operations'].pk}": self.store.pk})
        rows = self.by_kind(batch)
        self.assertEqual((rows["maintenance"].state, rows["operations"].dept), ("rejected", self.store))

    def test_the_opener_cant_approve_it(self):
        batch = self.make_batch()
        self.client.force_login(self.bm)
        self.client.post(reverse("claim_batch_act", args=[batch.pk]),
                         {"do": "route", "claims": [c.pk for c in batch.claims.all()]})
        self.assertEqual({c.state for c in batch.claims.all()}, {"approve"})

    def test_its_page_shows_each_person_what_they_may_see(self):
        batch = self.make_batch()
        url = reverse("claim_batch", args=[batch.pk])
        self.client.force_login(self.bm)
        self.assertContains(self.client.get(url), "نقص عدد: شيف")
        self.client.force_login(self.maint)
        page = self.client.get(url)
        self.assertContains(page, "فرن")
        self.assertNotContains(page, "نقص عدد")
        self.client.force_login(self.buyer)
        self.assertEqual(self.client.get(url).status_code, 404)


class ApprovalTabsTests(KindsSetup):
    def page(self, user, show=""):
        self.client.force_login(user)
        return self.client.get(reverse("approvals") + (f"?show={show}" if show else ""))

    def test_each_kind_has_its_own_tab(self):
        fault, ops = self.make_claim(urgency=None, equipment="فرن"), self.make_ops()
        page = self.page(self.ops, "maintenance")
        self.assertContains(page, "فرن")
        self.assertNotContains(page, "نقص عيش")
        counts = {code: n for code, _, n in page.context["tabs"]}
        self.assertEqual((counts["maintenance"], counts["operations"], counts["staff"]), (1, 1, 0))
        r = self.act(fault, self.ops, do="route", back="maintenance")
        self.assertRedirects(r, reverse("approvals") + "?show=maintenance")
        self.assertEqual([c.pk for c in self.page(self.ops, "maintenance").context["claims"]["kind"]["follow"]], [fault.pk])
        self.assertContains(self.page(self.ops), ops.equipment)   # «الكل»

    def test_a_batch_is_one_card(self):
        self.send(["0", "1"], **self.staff_data(), **self.fault_data())
        self.assertEqual(len(self.page(self.ops).context["claims"]["mine"]), 1)

    def test_whoever_only_approves_claims_may_open_it(self):
        self.ops.profile.caps = ["claim.view", "claim.approve"]
        self.ops.profile.save()
        self.make_claim(urgency=None, equipment="فرن")
        self.assertContains(self.page(self.ops), "فرن")

    def test_a_staff_claim_has_no_tab_for_the_others(self):
        self.make_staff()
        self.assertNotIn("staff", [code for code, _, _ in self.page(self.qm).context["tabs"]])

    def test_a_reports_tab_shows_that_report_only(self):
        page = self.page(self.qm, "r-quality")
        self.assertEqual(page.context["show"], "r-quality")
        self.assertTrue(all(e.kind == "quality" for e in page.context["mine"]))
