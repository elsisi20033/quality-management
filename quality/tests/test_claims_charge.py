"""The quality team's part of a claim (quality/claims/charge.py): they are told when a department gets it, they choose the
item it affects and who its score counts on, and the visit follows what they chose."""
import datetime
from importlib import import_module

from django.apps import apps
from django.urls import reverse
from django.utils import timezone

from .. import claims
from ..models import Branch, Claim, ClaimSettings, Role
from ..permissions import forget_roles
from .helpers import setUpModule, tearDownModule  # noqa: F401
from .test_operations_claims import OperationsSetup


class ChargeSetup(OperationsSetup):
    def decide(self, claim, who=None, item=None, charge="branch", **data):
        """The quality manager's (or `who`'s) decision, sent from the claim's page."""
        return self.act(claim, who or self.qm, do="charge", item=item or self.a.pk, charge=charge, **data)


class ChargeStepsTests(ChargeSetup):
    def asked(self, user):
        return [n for n in self.notes(user) if "حددوا البند المتأثر" in n]

    def test_the_quality_team_is_told_with_maintenance(self):
        self.post_claim()
        c = Claim.objects.get()
        for user in (self.qm, self.insp):
            self.assertEqual(len(self.asked(user)), 1, user)
            self.assertEqual(claims.dashboard_card(user)["charge"], 1)
        for user in (self.maint, self.bm, self.ops):
            self.assertEqual(self.asked(user), [])
        self.assertTrue(self.notes(self.maint))   # at the same time, not after the decision
        self.client.force_login(self.insp)
        self.assertContains(self.client.get(reverse("claims") + "?tab=charge"), "ثلاجة العرض")
        self.assertContains(self.client.get(reverse("claim_detail", args=[c.pk])), "حدد البند، ويتحمّل على مين")

    def test_an_operations_claim_asks_them_once_a_department_has_it(self):
        c = self.make_ops()
        self.assertEqual(self.asked(self.qm), [])
        self.decide(c)
        self.assertEqual(c.charge, "")
        self.act(c, self.ops, do="route", dept=self.store.pk)
        self.assertEqual(len(self.asked(self.qm)), 1)

    def test_only_supervisors_of_the_branch(self):
        far = self.user("insp9", "inspector", [Branch.objects.create(name="فرع بعيد")])
        c = self.make_claim()
        self.assertNotIn(far, claims.chargers(c))
        self.assertEqual(set(claims.chargers(c)), {self.qm, self.insp})

    def test_they_choose_the_item_and_the_department(self):
        c = self.make_claim()
        self.decide(c, who=self.insp, item=self.b.pk, charge=self.store.pk, note="التخزين غلط")
        self.assertEqual((c.item, c.charge, c.charge_dept, c.charged_by), (self.b, "dept", self.store, self.insp))
        self.assertEqual((c.state, c.charged_to), ("new", "المخازن"))
        for user in (self.maint, self.bm, self.keeper):   # keeper: the department it was put on
            self.assertTrue([n for n in self.notes(user) if "يتحمّل على المخازن" in n], user)
        self.client.force_login(self.keeper)
        self.assertContains(self.client.get(reverse("claim_detail", args=[c.pk])), "التخزين غلط")
        self.assertIsNone(claims.dashboard_card(self.qm))

    def test_both_answers_are_needed(self):
        c = self.make_claim(item=self.a)
        self.act(c, self.qm, do="charge", item="", charge="branch")
        self.act(c, self.qm, do="charge", item=self.a.pk)
        self.assertEqual(c.charge, "")
        self.decide(c, item="none")
        self.assertEqual((c.charge, c.item), ("branch", None))

    def test_nobody_else_decides(self):
        c = self.make_claim()
        for user in (self.bm, self.maint, self.ops):
            self.decide(c, who=user)
            self.assertEqual(c.charge, "", user)

    def test_it_can_be_changed_until_the_claim_is_over(self):
        c = self.make_claim()
        self.decide(c)
        self.decide(c, charge=self.dept.pk)
        self.assertEqual(c.charged_to, "الصيانة")
        claims.confirm(c, self.bm)
        self.decide(c)
        self.assertEqual(c.charged_to, "الصيانة")

    def test_given_back_by_the_department_it_was_put_on_asks_again(self):
        c = self.make_routed()
        self.decide(c, charge=self.store.pk)
        self.act(c, self.keeper, do="give_back", reason="دي مشتريات")
        self.assertEqual((c.charge, c.charge_dept), ("", None))
        before = len(self.asked(self.qm))
        self.act(c, self.ops, do="route", dept=self.buying.pk)
        self.assertEqual(len(self.asked(self.qm)), before + 1)

    def test_put_on_the_branch_it_stays_when_another_department_gets_it(self):
        c = self.make_routed()
        self.decide(c)
        claims.give_back(c, self.keeper, "دي مشتريات")
        claims.route(c, self.ops, self.buying)
        self.assertEqual(c.charge, "branch")


class HandOverTests(ChargeSetup):
    """The claim goes to the department it counts on, which answers it (charge.hand_over)."""

    def test_a_maintenance_claim_goes_to_the_department_it_counts_on(self):
        c = self.make_claim()
        Claim.objects.filter(pk=c.pk).update(late_step=1)
        self.decide(c, charge=self.buying.pk)
        self.assertEqual((c.dept, c.state, c.state_label, c.late_step), (self.buying, "new", "مستني رد المشتريات", 0))
        self.assertGreater(c.deadline, timezone.now())   # its time to answer starts again
        self.assertIn("بلاغ جديد", self.notes(self.buyer)[0])
        self.assertIn("لإدارة المشتريات", self.notes(self.maint)[0])
        self.assertTrue(claims.may_work(self.buyer, c))
        self.assertFalse(claims.may_work(self.maint, c))
        self.client.force_login(self.buyer)
        page = self.client.get(reverse("claim_detail", args=[c.pk]))
        self.assertContains(page, "رد المشتريات")
        self.assertEqual(page.context["others"], [])   # maintenance's own list isn't theirs

    def test_it_comes_back_when_the_decision_changes(self):
        for charge in (self.dept.pk, "branch"):
            c = self.make_claim()
            self.decide(c, charge=self.buying.pk)
            self.decide(c, charge=charge)
            self.assertEqual((c.dept, c.side), (None, "الصيانة"))
            self.assertTrue(claims.may_work(self.maint, c))

    def test_an_operations_claim_moves_too_and_stays_put_on_the_branch(self):
        c = self.make_routed()
        self.decide(c, charge=self.buying.pk)
        self.assertEqual(c.dept, self.buying)
        self.decide(c)
        self.assertEqual(c.dept, self.buying)

    def test_a_department_that_answered_keeps_it(self):
        c = self.make_claim()
        claims.work(c, self.maint, "working", due=self.date + datetime.timedelta(days=9))
        self.decide(c, charge=self.buying.pk)
        self.assertEqual((c.dept, c.charge_dept, c.state), (None, self.buying, "working"))

    def test_the_department_may_say_it_isnt_theirs(self):
        c = self.make_claim()
        self.decide(c, charge=self.buying.pk)
        self.act(c, self.buyer, do="give_back", reason="ده عطل")
        self.assertEqual((c.state, c.dept, c.charge), ("approve", None, ""))
        self.act(c, self.ops, do="route")
        self.assertEqual((c.state, c.side), ("new", "الصيانة"))

    def test_switched_off_it_stays_with_maintenance(self):
        ClaimSettings.objects.update(charge_moves=False)
        c = self.make_claim()
        self.decide(c, charge=self.buying.pk)
        self.assertEqual((c.dept, c.charge_dept), (None, self.buying))
        self.assertTrue(claims.may_work(self.maint, c))


class ChargeScoreTests(ChargeSetup):
    """Item a is rated 0 in the visit, b has the full score."""

    def line(self, claim):
        self.save_visit(**{f"claim_{self.a.pk}": str(claim.pk)})
        return self.visit().lines.get(item=self.a)

    def test_it_counts_on_the_department_they_chose(self):
        c = self.make_claim()
        self.decide(c, charge=self.buying.pk)
        self.assertEqual(self.line(c).department, self.buying)
        self.assertEqual(self.visit().totals()[2], 100)

    def test_left_on_the_branch_it_moves_nothing(self):
        c = self.make_claim()
        self.decide(c)
        self.client.force_login(self.insp)
        page = self.client.get(reverse("entry") + f"?branch={self.branch.pk}&date={self.date}&night=0")
        self.assertEqual((page.context["visit_claims"], page.context["branch_claims"]), ([], [c]))
        self.assertContains(page, "الجودة حمّلتها على الفرع")
        line = self.line(c)
        self.assertEqual((line.claim, line.department), (None, None))
        self.assertEqual(self.visit().totals()[2], 50)

    def test_before_they_decide_it_counts_on_whoever_repairs_it(self):
        self.assertEqual(self.line(self.make_claim()).department, self.dept)

    def test_a_saved_report_stays_as_it_was(self):
        c = self.make_claim()
        self.line(c)
        self.decide(c)
        self.assertEqual(self.visit().lines.get(item=self.a).department, self.dept)
        self.save_visit(photo=False, **{f"claim_{self.a.pk}": str(c.pk)})
        self.assertEqual(self.visit().lines.get(item=self.a).department, self.dept)


class ChargeSettingsTests(ChargeSetup):
    def test_switched_off_the_opener_chooses_the_item(self):
        ClaimSettings.objects.update(quality_decides=False)
        self.client.force_login(self.bm)
        form = reverse("claim_new") + f"?branch={self.branch.pk}"
        self.assertContains(self.client.get(form), 'name="p0-item"')
        self.post_claim()
        c = Claim.objects.get()
        self.assertEqual((c.item, self.notes(self.qm)), (self.a, []))
        self.decide(c)
        self.assertEqual(c.charge, "")
        ClaimSettings.objects.update(quality_decides=True)
        self.client.force_login(self.bm)
        self.assertNotContains(self.client.get(form), 'name="p0-item"')

    def test_not_asked_when_the_score_never_moves(self):
        ClaimSettings.objects.update(score_on=False)
        self.assertFalse(claims.waits_for_quality(self.make_claim()))
        self.assertTrue(claims.waits_for_quality(self.make_routed()))

    def test_the_update_gives_the_permission_to_the_quality_team(self):
        for role in Role.objects.exclude(code="admin"):
            role.caps = [c for c in role.caps if c != "claim_charge.edit"]
            role.save()
        import_module("quality.migrations.0102_quality_charges_claims").start(apps, None)
        forget_roles()
        have = {r.code for r in Role.objects.exclude(code="admin") if "claim_charge.edit" in r.caps}
        self.assertEqual(have, {"quality_manager", "inspector"})

    def test_the_api_says_who_it_counts_on(self):
        from ..api_more import data_claims
        from ..permissions import allowed_branches
        c = self.make_claim()
        get = lambda: data_claims(allowed_branches(self.qm), user=self.qm)["results"][0]["counts_on"]
        self.assertIsNone(get())
        self.decide(c, charge=self.store.pk)
        self.assertEqual(get(), "المخازن")
