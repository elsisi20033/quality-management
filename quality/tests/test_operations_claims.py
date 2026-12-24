"""Operations claims («البلاغات», quality/claims/): whoever approves the claim sends it to a department,
the department answers or gives it back, and the score of the same problem in a visit counts on that department."""
import datetime
from importlib import import_module

from django.apps import apps
from django.urls import reverse
from django.utils import timezone

from .. import claims
from ..models import Branch, Claim, ClaimPolicy, ClaimSettings, Department, Role
from ..permissions import forget_roles
from .helpers import _jpeg, setUpModule, tearDownModule  # noqa: F401
from .test_claims import ClaimSetup


class OperationsSetup(ClaimSetup):
    """ClaimSetup, with a warehouse and purchasing whose people have none of the sales branches."""

    def setUp(self):
        super().setUp()
        self.store_branch = Branch.objects.create(name="المخزن الرئيسي")
        self.store = Department.objects.create(name="المخازن")
        self.buying = Department.objects.create(name="المشتريات")
        for code, dept in (("keeper", self.store), ("buyer", self.buying)):
            Role.objects.create(code=code, name=code, department=dept, caps=["claim.view", "claim.edit", "claim_work.edit"],
                                parent=Role.objects.get(code="admin"))
        self.allow("ops")
        forget_roles()
        self.keeper = self.user("keeper1", "keeper", [self.store_branch])
        self.buyer = self.user("buyer1", "buyer", [self.store_branch])
        ClaimSettings.get().ops_departments.set([self.store, self.buying])

    def allow(self, job, box="claim.approve"):
        role = Role.objects.get(code=job)
        role.caps = [*role.caps, box]
        role.save()
        forget_roles()

    def make_ops(self, days_ago=3, **fields):
        """An operations claim of the branch manager's, still waiting for approval."""
        return self.make_claim(days_ago, kind="operations", equipment="نقص عيش", **fields)

    def make_routed(self, days_ago=2):
        """One the manager sent to the warehouse some days ago."""
        c = self.make_ops(days_ago + 1)
        claims.route(c, self.ops, self.store)
        c.routed_at = timezone.now() - datetime.timedelta(days=days_ago)
        c.save()
        return c


class OperationsStepsTests(OperationsSetup):
    def test_it_goes_to_whoever_approves_not_to_a_department(self):
        self.post_claim(kind="operations", equipment="نقص عيش", suggested=self.store.pk, photos=_jpeg())
        c = Claim.objects.get()
        self.assertEqual((c.kind, c.state, c.dept, c.suggested), ("operations", "approve", None, self.store))
        self.assertIn("مستني موافقتك", self.notes(self.ops)[0])
        for other in (self.sector, self.maint, self.keeper):
            self.assertEqual(self.notes(other), [])
        self.client.force_login(self.ops)
        self.assertContains(self.client.get(reverse("claim_detail", args=[c.pk])), "البلاغ مستني موافقتك")
        self.assertEqual(claims.dashboard_card(self.ops)["approve"], 1)

    def test_nobody_approves_their_own(self):
        self.allow("ops", "claim.edit")
        self.allow("sector")
        c = claims.open_claim(self.ops, self.branch, kind="operations", equipment="x", problem="y", urgency=self.urgent)
        self.assertEqual(claims.approvers(c), [self.sector])
        self.act(c, self.ops, do="route", dept=self.store.pk)
        self.assertEqual(c.state, "approve")
        self.act(c, self.sector, do="route", dept=self.store.pk)
        self.assertEqual(c.state, "new")

    def test_several_people_may_hold_the_permission(self):
        self.allow("sector")
        self.allow("quality_manager")
        c = self.make_ops()
        self.assertEqual({u.pk for u in claims.approvers(c)}, {self.ops.pk, self.sector.pk, self.qm.pk})
        for one in (self.ops, self.sector, self.qm):
            self.assertIn("مستني موافقتك", self.notes(one)[0])
        self.act(c, self.qm, do="route", dept=self.store.pk)
        self.assertEqual(c.state, "new")
        self.act(c, self.ops, do="refuse", reason="لأ")   # the first one decided
        self.assertEqual(c.state, "new")

    def test_the_permission_may_be_ticked_for_one_person_on_the_users_page(self):
        c = self.make_ops()
        self.act(c, self.sector, do="route", dept=self.store.pk)
        self.assertEqual(c.state, "approve")   # above the opener in the chart, but without the permission
        profile = self.sector.profile
        profile.caps = [*Role.objects.get(code="sector").caps, "claim.approve"]
        profile.save()
        self.act(c, self.sector, do="route", dept=self.store.pk)
        self.assertEqual(c.state, "new")

    def test_it_is_only_for_the_branches_they_see(self):
        far = self.user("bm9", "branch_manager", [self.store_branch])
        far.profile.caps = ["claim.view", "claim.approve"]
        far.profile.save()
        self.assertEqual(claims.approvers(self.make_ops()), [self.ops])

    def test_with_nobody_to_approve_it_goes_to_the_admin(self):
        admin = self.user("root", "admin")
        role = Role.objects.get(code="ops")
        role.caps = [c for c in role.caps if c != "claim.approve"]
        role.save()
        forget_roles()
        c = claims.open_claim(self.keeper, self.store_branch, kind="operations", equipment="x", problem="y",
                              urgency=self.urgent)
        self.assertEqual(claims.approvers(c), [admin])

    def test_sent_to_a_department_that_answers_and_the_branch_confirms(self):
        c = self.make_ops()
        self.act(c, self.ops, do="route", dept=self.store.pk, note="ضروري قبل الخميس")
        self.assertEqual((c.state, c.dept), ("new", self.store))
        self.assertIsNotNone(c.routed_at)
        self.assertIn("نقص عيش", self.notes(self.keeper)[0])   # though the branch isn't one of theirs
        self.assertEqual(self.notes(self.buyer), [])
        self.assertIn("المخازن", self.notes(self.bm)[0])
        self.client.force_login(self.keeper)
        self.assertContains(self.client.get(reverse("claims")), "نقص عيش")
        due = timezone.localdate() + datetime.timedelta(days=1)
        self.act(c, self.keeper, do="work", state="working", due=due.isoformat(), note="التوريد بكرة")
        self.assertEqual((c.state, c.due), ("working", due))
        self.act(c, self.keeper, do="work", state="fixed")
        self.act(c, self.bm, do="reopen", reason="ناقص نص الكمية")
        self.assertEqual((c.state, c.dept), ("new", self.store))
        self.act(c, self.keeper, do="work", state="fixed")
        self.act(c, self.bm, do="confirm")
        self.assertEqual(c.state, "closed")

    def test_only_its_own_department_answers(self):
        c = self.make_routed()
        for other in (self.buyer, self.maint):
            self.act(c, other, do="work", state="fixed")
            self.assertEqual(c.state, "new")
        self.client.force_login(self.buyer)
        self.assertEqual(self.client.get(reverse("claim_detail", args=[c.pk])).status_code, 404)
        fault = self.make_claim()
        self.act(fault, self.keeper, do="work", state="fixed")
        self.assertEqual(fault.state, "new")

    def test_the_department_doesnt_confirm_its_own_work(self):
        self.keeper.profile.branches.add(self.branch)
        c = self.make_routed()
        claims.work(c, self.keeper, "fixed")
        self.act(c, self.keeper, do="confirm")
        self.assertEqual(c.state, "fixed")
        self.assertIsNone(claims.dashboard_card(self.keeper))

    def test_the_manager_asks_for_details_and_the_opener_adds_them(self):
        c = self.make_ops()
        self.act(c, self.ops, do="ask")
        self.assertEqual(c.state, "approve")   # a reason is needed
        self.act(c, self.ops, do="ask", reason="كام كيلو؟")
        self.assertEqual((c.state, c.deadline), ("info", None))
        self.assertIn("كام كيلو؟", self.notes(self.bm)[0])
        self.assertEqual(claims.dashboard_card(self.bm)["info"], 1)
        self.act(c, self.bm, do="details", reason="20 كيلو", photos=_jpeg())
        self.assertEqual((c.state, c.photos.count()), ("approve", 1))
        self.assertIn("20 كيلو", c.problem)

    def test_the_manager_refuses(self):
        c = self.make_ops()
        self.act(c, self.ops, do="refuse", reason="اتحلت امبارح")
        self.assertEqual(c.state, "rejected")
        self.assertIn("اتحلت امبارح", self.notes(self.bm)[0])
        self.act(c, self.ops, do="route", dept=self.store.pk)
        self.assertEqual(c.state, "rejected")
        self.client.force_login(self.bm)
        self.assertContains(self.client.get(reverse("claims") + "?tab=closed"), "نقص عيش")

    def test_a_department_gives_back_what_isnt_its_own(self):
        c = self.make_routed()
        r = self.act(c, self.keeper, do="give_back", reason="دي مشتريات")
        self.assertRedirects(r, reverse("claims"))   # it isn't theirs to see any more
        self.assertEqual((c.state, c.dept), ("approve", None))
        self.assertIn("المخازن رجّعت", self.notes(self.ops)[0])
        self.act(c, self.ops, do="route", dept=self.buying.pk)
        self.assertEqual(c.dept, self.buying)
        self.assertIn("نقص عيش", self.notes(self.buyer)[0])

    def test_only_the_chosen_departments_can_be_picked(self):
        c = self.make_ops()
        self.act(c, self.ops, do="route", dept=self.dept.pk)
        self.assertEqual(c.state, "approve")

    def test_late_with_the_manager_then_those_above(self):
        c = self.make_ops()
        self.assertEqual(claims.sweep(c.deadline + datetime.timedelta(minutes=1)), 1)
        self.assertIn("مستني الموافقة", self.notes(self.ops)[0])
        claims.sweep(c.deadline + datetime.timedelta(hours=25))
        self.assertIn("🚨", self.notes(self.sector)[0])


class ClaimsLinkTests(OperationsSetup):
    """«البلاغات» in the main menu."""

    def in_main_menu(self, user):
        self.client.force_login(user)
        page = self.client.get(reverse("claims"))
        in_name_menu = [p["label"] for g in page.context["menu_groups"] for p in g["pages"]]
        self.assertNotEqual(page.context["claims_link"], "البلاغات" in in_name_menu)   # in one of them, never both
        return page.context["claims_link"]

    def test_it_is_there_for_whoever_opens_approves_or_answers(self):
        for user in (self.bm, self.ops, self.maint, self.keeper):
            self.assertTrue(self.in_main_menu(user), user)
        self.assertContains(self.client.get(reverse("claims")), f'<a href="{reverse("claims")}" class="on"')
        self.assertFalse(self.in_main_menu(self.user("reader", "viewer")))   # only reads them


class OperationsScoreTests(OperationsSetup):
    """Item a is rated 0 and the claim is about it."""

    def answer(self, claim):
        self.save_visit(**{f"claim_{self.a.pk}": str(claim.pk)})
        return self.visit().lines.get(item=self.a)

    def test_the_same_problem_counts_on_the_department(self):
        c = self.make_routed()
        line = self.answer(c)
        self.assertEqual((line.claim, line.department), (c, self.store))
        self.assertEqual(self.visit().totals()[2], 100)
        self.assertContains(self.client.get(reverse("detail", args=[self.visit().pk])), "محسوب على المخازن")

    def test_it_stays_on_the_branch_until_the_manager_sends_it(self):
        self.assertIsNone(self.answer(self.make_ops()).claim)
        self.assertEqual(self.visit().totals()[2], 50)

    def test_sent_after_the_visit_doesnt_count(self):
        self.assertIsNone(self.answer(self.make_routed(days_ago=0)).claim)

    def test_a_refused_one_doesnt_count(self):
        c = self.make_routed()
        claims.refuse(c, self.ops, "لأ")
        self.assertIsNone(self.answer(c).claim)

    def test_moving_it_can_be_switched_off_on_its_own(self):
        c, fault = self.make_routed(), self.make_claim()
        ClaimSettings.objects.update(ops_score_on=False)
        start = timezone.now() - datetime.timedelta(days=1)
        self.assertEqual(claims.covering(self.branch, "quality", start), [fault])
        ClaimSettings.objects.update(ops_score_on=True, score_on=False)
        self.assertEqual(claims.covering(self.branch, "quality", start), [c])


class OperationsSettingsTests(OperationsSetup):
    def test_switched_off_only_maintenance_opens(self):
        ClaimSettings.objects.update(ops_on=False)
        self.assertRedirects(self.post_claim(kind="operations"), reverse("claims"))
        self.assertFalse(Claim.objects.exists())
        self.post_claim()
        self.assertEqual(Claim.objects.get().kind, "maintenance")

    def test_works_before_the_maintenance_department_is_chosen(self):
        ClaimSettings.objects.update(department=None)
        self.post_claim(kind="operations")
        self.assertEqual(Claim.objects.get().state, "approve")

    def test_no_department_chosen_offers_all_but_maintenance(self):
        ClaimSettings.get().ops_departments.clear()
        offered = claims.route_departments()
        self.assertIn(self.store, offered)
        self.assertNotIn(self.dept, offered)

    def test_the_managers_time_comes_from_the_settings_or_the_urgency(self):
        ClaimPolicy.objects.filter(kind="operations").update(approve_hours=2)
        for hours, urgency_hours in ((2, 4), (1, 1)):
            self.urgent.hours = urgency_hours
            c = claims.open_claim(self.bm, self.branch, kind="operations", equipment="x", problem="y",
                                  urgency=self.urgent)
            self.assertAlmostEqual((c.deadline - c.opened_at).total_seconds(), hours * 3600, delta=5)

    def test_the_update_prepares_the_departments_that_are_there(self):
        Role.objects.filter(code="keeper").update(caps=["supplier.view"])
        ClaimSettings.get().ops_departments.clear()
        import_module("quality.migrations.0099_operations_claims").start(apps, None)
        self.assertEqual(set(ClaimSettings.get().ops_departments.all()), {self.store, self.buying})
        self.assertEqual(Role.objects.get(code="keeper").caps, ["supplier.view", "claim.view", "claim_work.edit"])

    def test_the_update_gives_the_box_to_the_managers_of_whoever_opens(self):
        for role in Role.objects.all():
            role.caps = [c for c in role.caps if c != "claim.approve"]
            role.save()
        import_module("quality.migrations.0099_operations_claims").start(apps, None)
        self.assertEqual({r.code for r in Role.objects.exclude(code="admin") if "claim.approve" in r.caps}, {"ops", "sector"})

    def test_the_api_gives_the_kind_and_the_department(self):
        from ..api_more import data_claims
        from ..permissions import allowed_branches
        self.make_routed()
        self.make_claim()
        out = data_claims(allowed_branches(self.keeper), user=self.keeper)
        self.assertEqual([(r["kind"], r["department"]) for r in out["results"]], [("operations", "المخازن")])
        out = data_claims(allowed_branches(self.qm), kind="maintenance", user=self.qm)
        chosen = next(f["value"] for f in out["settings"]["fields"] if f["key"] == "ops_departments")
        self.assertEqual((out["count"], set(chosen)), (1, {"المخازن", "المشتريات"}))
