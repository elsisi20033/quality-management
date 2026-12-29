"""«البلاغات» (quality/claims/): opening a claim and its steps, the alerts, being late, the settings, and moving the
score of a reported fault from the branch to maintenance in a visit."""
import datetime

from django.urls import reverse
from django.utils import timezone

from .. import claims, owned
from ..deleted import for_good
from ..models import (AlertSetting, ApprovalPolicy, Claim, ClaimEvent, ClaimPolicy, ClaimSettings, ClaimStaffProblem, ClaimUrgency, CorrectiveAction,
                      Department, DeptAction, EvaluationLine, ItemScope, MaintenanceType, Role)
from .helpers import ApprovalSetup, _jpeg, setUpModule, tearDownModule  # noqa: F401


class ClaimSetup(ApprovalSetup):
    """The branch of ApprovalSetup, with a maintenance department and its manager."""

    def setUp(self):
        super().setUp()
        from ..permissions import forget_roles
        self.dept = Department.objects.create(name="الصيانة")
        Role.objects.create(code="maint", name="مدير الصيانة", department=self.dept,
                            caps=["claim.view", "claim_work.edit", "view_all"])
        for role in Role.objects.filter(code__in=("ops", "sector")):   # as whoever opens the branch's reports
            role.caps = [*role.caps, "claim.view"]
            role.save()
        forget_roles()
        self.maint = self.user("maint1", "maint")
        ClaimSettings.objects.update_or_create(pk=ClaimSettings.get().pk, defaults={"department": self.dept})
        self.urgent = ClaimUrgency.objects.get(name="عاجل")

    def make_claim(self, days_ago=3, item=None, **fields):
        """A claim opened some days before the visit (ApprovalSetup's visit is yesterday's)."""
        c = claims.open_claim(self.bm, self.branch, equipment=fields.pop("equipment", "ثلاجة العرض"),
                              problem="مش بتسقّع", item=item or self.a, urgency=fields.pop("urgency", self.urgent), **fields)
        c.opened_at = timezone.now() - datetime.timedelta(days=days_ago)
        c.save()
        return c

    def post_claim(self, **data):
        self.client.force_login(self.bm)
        return self.client.post(reverse("claim_new"), {
            "branch": self.branch.pk, "equipment": "ثلاجة العرض", "problem": "مش بتسقّع", "urgency": self.urgent.pk,
            "item": self.a.pk, **data})

    def act(self, claim, who, **data):
        self.client.force_login(who)
        r = self.client.post(reverse("claim_act", args=[claim.pk]), data)
        claim.refresh_from_db()
        return r


class ClaimStepsTests(ClaimSetup):
    def test_branch_opens_one_and_maintenance_is_told(self):
        self.post_claim(interim="نقلنا الأكل", photos=_jpeg())
        c = Claim.objects.get()
        self.assertEqual((c.state, c.item, c.photos.count(), c.interim), ("new", None, 1, "نقلنا الأكل"))
        self.assertAlmostEqual((c.deadline - c.opened_at).total_seconds(), 4 * 3600, delta=5)
        self.assertIn("ثلاجة العرض", self.notes(self.maint)[0])
        self.assertEqual(self.maint.notifications.get().kind, "claims")

    def test_the_form_says_what_is_missing(self):
        r = self.post_claim(equipment="", urgency="")
        self.assertContains(r, "اكتب المعدة")
        self.assertContains(r, "اختار درجة الاستعجال")
        self.assertFalse(Claim.objects.exists())

    def test_warns_when_one_is_open_about_the_same_thing(self):
        self.post_claim()
        self.assertContains(self.post_claim(equipment=" ثلاجة  العرض", item=""), "فيه بلاغ مفتوح لنفس الحاجة")
        self.assertEqual(Claim.objects.count(), 1)
        self.post_claim(same_ok="1")
        self.assertEqual(Claim.objects.count(), 2)

    def test_from_the_repair_date_to_the_branch_confirming(self):
        c = self.make_claim()
        due = timezone.localdate() + datetime.timedelta(days=2)
        self.act(c, self.maint, do="work", state="parts", due=due.isoformat(), note="الكمبروسر جاي")
        self.assertEqual((c.state, c.due), ("parts", due))
        self.assertEqual(timezone.localdate(c.deadline), due)
        self.assertIn("مستني قطعة غيار", self.notes(self.bm)[0])
        self.act(c, self.maint, do="work", state="fixed", photos=_jpeg())
        self.assertEqual((c.state, c.photos.get().after), ("fixed", True))
        self.act(c, self.bm, do="reopen", reason="لسه بتفصل")
        self.assertEqual((c.state, c.reopened, c.due), ("new", 1, None))
        self.assertIn("لسه بتفصل", self.notes(self.maint)[0])
        self.act(c, self.maint, do="work", state="fixed")
        self.act(c, self.bm, do="confirm")
        self.assertEqual(c.state, "closed")
        self.assertIsNotNone(c.closed_at)
        self.assertEqual(c.events.count(), 7)   # with «عاجل: راح للإدارة من غير ما يستنى الاعتماد»
        self.assertContains(self.client.get(reverse("claim_detail", args=[c.pk])), "الكمبروسر جاي")

    def test_a_repair_date_is_needed_until_it_is_fixed(self):
        c = self.make_claim()
        yesterday = (timezone.localdate() - datetime.timedelta(days=1)).isoformat()
        for due in ("", yesterday):
            self.act(c, self.maint, do="work", state="working", due=due)
            self.assertEqual(c.state, "new")

    def test_each_side_does_only_its_own_step(self):
        c = self.make_claim()
        self.act(c, self.bm, do="work", state="fixed")
        self.assertEqual(c.state, "new")
        claims.work(c, self.maint, "fixed")
        self.act(c, self.maint, do="confirm")
        self.assertEqual(c.state, "fixed")

    def test_people_of_another_branch_dont_see_it(self):
        from ..models import Branch
        other = self.user("bm2", "branch_manager", [Branch.objects.create(name="فرع تاني")])
        c = self.make_claim()
        self.client.force_login(other)
        self.assertEqual(self.client.get(reverse("claim_detail", args=[c.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("claims")), "ثلاجة العرض")
        self.client.post(reverse("claim_new"), {"branch": self.branch.pk, "equipment": "x", "problem": "y",
                                                "urgency": self.urgent.pk})
        self.assertFalse(Claim.objects.filter(equipment="x").exists())

    def test_opening_needs_its_permission(self):
        self.client.force_login(self.insp)
        self.assertEqual(self.client.get(reverse("claim_new")).status_code, 403)

    def test_deleting_one_goes_to_the_trash(self):
        from ..models import DeletedRecord
        c = self.make_claim()
        admin = self.user("root", "admin")
        self.client.force_login(self.bm)
        self.assertEqual(self.client.post(reverse("claim_delete", args=[c.pk])).status_code, 403)
        self.client.force_login(admin)
        self.client.post(reverse("claim_delete", args=[c.pk]))
        self.assertFalse(Claim.objects.exists())
        self.client.post(reverse("deleted_restore", args=[DeletedRecord.objects.latest("pk").pk]))
        self.assertEqual(Claim.objects.get().equipment, "ثلاجة العرض")

    def test_its_photos_open_for_its_own_people_only(self):
        from ..models import Branch
        self.post_claim(photos=_jpeg())
        url = Claim.objects.get().photos.get().image.url
        self.client.force_login(self.maint)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.force_login(self.user("bm2", "branch_manager", [Branch.objects.create(name="فرع تاني")]))
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_the_list_and_the_dashboard_show_what_waits(self):
        c = self.make_claim()
        self.client.force_login(self.maint)
        self.assertContains(self.client.get(reverse("claims")), "ثلاجة العرض")
        self.assertEqual(claims.dashboard_card(self.maint)["open"], 1)
        self.assertIsNone(claims.dashboard_card(self.bm))
        claims.work(c, self.maint, "fixed")
        self.assertEqual(claims.dashboard_card(self.bm)["fixed"], 1)
        self.client.force_login(self.bm)
        self.assertContains(self.client.get(reverse("claims") + "?tab=fixed"), "ثلاجة العرض")
        self.assertContains(self.client.get(reverse("dashboard")), "clm-card")

    def test_the_admins_get_it_when_nobody_does_the_work(self):
        admin = self.user("root", "admin")
        self.make_claim()
        self.assertEqual(self.notes(admin), [])
        self.maint.is_active = False
        self.maint.save()
        self.make_claim(equipment="فرن")
        self.assertEqual(len(self.notes(admin)), 1)


class LateClaimTests(ClaimSetup):
    def test_told_once_when_late_then_those_above(self):
        c = self.make_claim()
        self.assertEqual(claims.sweep(c.deadline - datetime.timedelta(minutes=1)), 0)
        after = c.deadline + datetime.timedelta(minutes=1)
        self.assertEqual((claims.sweep(after), claims.sweep(after)), (1, 0))
        self.assertIn("عدى ميعاده", self.notes(self.ops)[0])
        self.assertEqual(self.notes(self.sector), [])
        later = c.deadline + datetime.timedelta(hours=25)
        self.assertEqual((claims.sweep(later), claims.sweep(later)), (1, 0))
        self.assertIn("🚨", self.notes(self.sector)[0])

    def test_the_hours_come_from_the_settings(self):
        ClaimPolicy.objects.filter(kind="maintenance").update(escalate_hours=2)
        ClaimUrgency.objects.filter(pk=self.urgent.pk).update(hours=1)
        self.urgent.refresh_from_db()
        c = self.make_claim()
        self.assertLess(c.deadline, timezone.now() + datetime.timedelta(hours=1, minutes=1))
        claims.sweep(c.deadline + datetime.timedelta(minutes=1))
        self.assertEqual(claims.sweep(c.deadline + datetime.timedelta(hours=3)), 1)

    def test_a_fixed_one_isnt_late(self):
        c = self.make_claim()
        claims.work(c, self.maint, "fixed")
        self.assertEqual(claims.sweep(c.deadline + datetime.timedelta(days=9)), 0)


class ClaimScoreTests(ClaimSetup):
    """Items a and b are out of 10 each. a: rated 0 with a claim about it, b: rated 2 (full score)."""

    def lines(self):
        return {l.item_id: l for l in self.visit().lines.all()}

    def test_same_problem_counts_on_maintenance(self):
        c = self.make_claim()
        self.save_visit(**{f"claim_{self.a.pk}": str(c.pk)})
        line = self.lines()[self.a.pk]
        self.assertEqual((line.claim, line.department, line.claimed_at), (c, self.dept, c.opened_at))
        self.assertEqual(self.visit().totals()[2], 100)
        self.assertEqual(self.visit().owned_totals(), [])   # a list of things to do, no percentage (test_moved.py)
        page = self.client.get(reverse("detail", args=[self.visit().pk]))
        self.assertContains(page, "مبلّغ عنه يوم")
        self.assertContains(self.client.get(reverse("detail", args=[self.visit().pk])), "محسوب على الصيانة")
        self.assertContains(self.client.get(reverse("claim_detail", args=[c.pk])), "أكّد فيها نفس المشكلة")

    def test_the_sections_percentage_is_the_branchs_own(self):
        self.b.section = self.a.section
        self.b.save()
        c = self.make_claim()
        self.save_visit(**{f"claim_{self.a.pk}": str(c.pk)})
        page = self.client.get(reverse("detail", args=[self.visit().pk]))
        self.assertEqual([s["pct"] for s in page.context["sections"]], [100])

    def test_another_problem_stays_on_the_branch(self):
        self.make_claim()
        self.save_visit(**{f"claim_{self.a.pk}": "0"})
        self.assertIsNone(self.lines()[self.a.pk].department)
        self.assertEqual(self.visit().totals()[2], 50)

    def test_without_an_answer_it_is_the_reported_problem(self):
        c = self.make_claim()
        self.make_claim(days_ago=2)
        self.save_visit()
        self.assertEqual(self.lines()[self.a.pk].claim, c)
        self.assertEqual(self.visit().totals()[2], 100)

    def test_a_good_rating_needs_no_answer_and_moves_nothing(self):
        c = self.make_claim()
        self.save_visit(ra=2, **{f"claim_{self.a.pk}": str(c.pk)})
        self.assertIsNone(self.lines()[self.a.pk].claim)

    def test_a_claim_counts_on_its_own_item_only(self):
        c = self.make_claim()
        self.save_visit(ra=2, rb=0, **{f"claim_{self.b.pk}": str(c.pk)})
        self.assertIsNone(self.lines()[self.b.pk].claim)

    def test_a_claim_shows_only_in_the_report_of_its_item(self):
        c = self.make_claim()
        no_item = self.make_claim(equipment="فرن")
        Claim.objects.filter(pk=no_item.pk).update(item=None)
        now = timezone.now()
        self.assertEqual(claims.covering(self.branch, "quality", now), [c])
        self.assertEqual(claims.covering(self.branch, "maintenance", now), [])

    def test_a_saved_line_keeps_its_claim_when_the_claims_item_changes(self):
        c = self.make_claim()
        self.save_visit()
        Claim.objects.filter(pk=c.pk).update(item=self.b)
        self.save_visit(photo=False, **{f"claim_{self.a.pk}": str(c.pk)})
        self.assertEqual(self.lines()[self.a.pk].claim, c)

    def test_one_opened_after_the_visit_began_doesnt_count(self):
        c = self.make_claim(days_ago=0)
        self.save_visit(**{f"claim_{self.a.pk}": str(c.pk)})
        self.assertIsNone(self.lines()[self.a.pk].claim)
        self.assertEqual(self.visit().totals()[2], 50)

    def test_opened_while_the_form_is_open_doesnt_count(self):
        today = timezone.localdate()
        form_at = str(int((timezone.now() - datetime.timedelta(hours=1)).timestamp()))
        c = self.make_claim(days_ago=0)
        self.save_visit(date=today, form_at=form_at, **{f"claim_{self.a.pk}": str(c.pk)})
        self.assertIsNone(EvaluationLine.objects.get(item=self.a).claim)

    def test_one_the_branch_confirmed_as_fixed_doesnt_count(self):
        c = self.make_claim(days_ago=5)
        claims.confirm(c, self.bm)
        Claim.objects.filter(pk=c.pk).update(closed_at=timezone.now() - datetime.timedelta(days=3))
        self.save_visit(**{f"claim_{self.a.pk}": str(c.pk)})
        self.assertIsNone(self.lines()[self.a.pk].claim)

    def test_it_counts_until_its_department_says_it_is_fixed(self):
        c = self.make_claim()
        now = timezone.now
        self.assertEqual(claims.covering(self.branch, "quality", now()), [c])
        claims.work(c, self.maint, "fixed")   # the branch hasn't confirmed yet
        self.assertEqual(claims.covering(self.branch, "quality", now()), [])
        claims.reopen(c, self.bm, "لسه")
        self.assertEqual(claims.covering(self.branch, "quality", now()), [c])

    def test_the_form_asks_and_keeps_the_answer(self):
        c = self.make_claim()
        url = reverse("entry") + f"?branch={self.branch.pk}&date={self.date}&night=0"
        self.client.force_login(self.insp)
        page = self.client.get(url)
        self.assertContains(page, "الفرع مبلّغ قبل الزيارة")
        self.assertContains(page, 'class="clm-ask"', count=1)
        self.assertContains(page, f'name="claim_{self.a.pk}" value="{c.pk}" checked')
        self.save_visit(night_set="1", **{f"claim_{self.a.pk}": str(c.pk)})
        self.assertEqual(self.client.get(url).context["claim_answers"], {self.a.pk: str(c.pk)})

    def test_changing_the_answer_gives_it_back_and_is_in_the_history(self):
        c = self.make_claim()
        self.save_visit(**{f"claim_{self.a.pk}": str(c.pk)})
        # closed since: the saved report still offers it
        claims.confirm(c, self.bm)
        self.save_visit(photo=False, **{f"claim_{self.a.pk}": str(c.pk)})
        self.assertEqual(self.lines()[self.a.pk].claim, c)
        self.save_visit(photo=False, **{f"claim_{self.a.pk}": "0"})
        self.assertIsNone(self.lines()[self.a.pk].department)
        kinds = [d["kind"] for change in self.visit().changes.all() for d in change.details]
        self.assertIn("claim", kinds)

    def test_the_report_stays_the_same_when_the_claim_is_deleted(self):
        c = self.make_claim()
        self.save_visit(**{f"claim_{self.a.pk}": str(c.pk)})
        c.delete()
        self.assertEqual(self.visit().totals()[2], 100)
        self.save_visit(photo=False)
        self.assertEqual(self.lines()[self.a.pk].department, self.dept)

    def test_the_items_department_setting_leaves_it_alone(self):
        c = self.make_claim()
        self.save_visit(**{f"claim_{self.a.pk}": str(c.pk)})
        owned.set_item_department(self.a, None)
        self.assertEqual(self.lines()[self.a.pk].department, self.dept)

    def test_no_second_task_for_the_same_fault(self):
        c = self.make_claim()
        self.save_visit(**{f"claim_{self.a.pk}": str(c.pk)})
        self.approve(self.visit())
        self.assertFalse(DeptAction.objects.exists())
        self.assertFalse(CorrectiveAction.objects.exists())

    def test_applies_to_the_maintenance_report_too(self):
        with for_good():
            ItemScope.objects.filter(item=self.b).delete()
        self.a.kind = "maintenance"
        self.a.save()
        c = self.make_claim()
        self.client.force_login(self.insp)
        self.client.post(reverse("entry"), {
            "report": "maintenance", "branch": self.branch.pk, "date": self.date.isoformat(),
            f"item_{self.a.pk}": "0", f"note_{self.a.pk}": "عطلانة", f"photo_{self.a.pk}": _jpeg(),
            f"claim_{self.a.pk}": str(c.pk)})
        self.assertEqual(EvaluationLine.objects.get(item=self.a).claim, c)


class ClaimSettingsTests(ClaimSetup):
    def visit_asks(self):
        self.client.force_login(self.insp)
        page = self.client.get(reverse("entry") + f"?branch={self.branch.pk}&date={self.date}&night=0")
        return bool(page.context["visit_claims"])

    def test_moving_the_score_can_be_switched_off_or_kept_to_some_reports(self):
        self.make_claim()
        self.assertTrue(self.visit_asks())
        for change in ({"score_on": False}, {"score_on": True, "kinds": ["maintenance"]},
                       {"kinds": ["quality"], "enabled": False}, {"enabled": True, "department": None}):
            ClaimSettings.objects.update(**change)
            self.assertFalse(self.visit_asks(), change)

    def test_nothing_opens_before_the_department_is_chosen(self):
        ClaimSettings.objects.update(department=None)
        self.assertRedirects(self.post_claim(), reverse("claims"))
        self.assertFalse(Claim.objects.exists())
        self.client.force_login(self.user("root", "admin"))
        self.assertContains(self.client.get(reverse("settings")), "البلاغات مستنية تختار إدارة الصيانة")

    def test_a_photo_can_be_required(self):
        ClaimSettings.objects.update(need_photo=True)
        self.assertContains(self.post_claim(), "الصورة مطلوبة")

    def test_the_page_saves_the_settings_and_the_urgencies(self):
        self.client.force_login(self.qm)
        page = self.client.get(reverse("claim_settings"))
        form, urgencies = page.context["form"], page.context["urgencies"]
        data = {"enabled": "on", "department": self.dept.pk, "score_on": "on", "kinds": ["quality"],
                "max_photos": 3, "max_problems": 4, "suggest_items": 2, "evidence_days": 10,
                "report_photos": 2, "report_most": 50, "report_note": "برجاء المعاينة"}
        self.assertEqual(set(form.fields) - set(data), {"need_photo", "working_days", "evidence_item", "ops_on", "ops_score_on",
                                                        "staff_on", "hr_department",
                                                        "quality_decides", "many_items", "moved_in_level", "charge_moves",
                                                        "ops_departments", "sort_remember"})
        data.update({"u-TOTAL_FORMS": urgencies.total_form_count(), "u-INITIAL_FORMS": urgencies.initial_form_count()})
        for i, u in enumerate(ClaimUrgency.objects.all()):
            data.update({f"u-{i}-id": u.pk, f"u-{i}-name": u.name, f"u-{i}-hours": 9, f"u-{i}-tone": u.tone,
                         f"u-{i}-active": "on"})
        problems = page.context["problems"]
        data.update({"p-TOTAL_FORMS": problems.total_form_count(), "p-INITIAL_FORMS": problems.initial_form_count()})
        for i, row in enumerate(ClaimStaffProblem.objects.all()):
            data.update({f"p-{i}-id": row.pk, f"p-{i}-name": row.name, f"p-{i}-order": i, f"p-{i}-active": "on"})
        data.update({"p-5-order": 0, "p-5-active": "on"})   # the empty row, as the page sends it
        types = page.context["types"]
        data.update({"m-TOTAL_FORMS": types.total_form_count(), "m-INITIAL_FORMS": types.initial_form_count()})
        for i, row in enumerate(MaintenanceType.objects.all()):
            data.update({f"m-{i}-id": row.pk, f"m-{i}-name": row.name, f"m-{i}-order": i, f"m-{i}-active": "on"})
        data.update({"m-2-name": "تكييف", "m-2-order": 3, "m-2-active": "on"})
        data.update({"u-3-name": "ممكن يستنى", "u-3-hours": 200, "u-3-tone": "good", "u-3-active": "on"})
        self.assertRedirects(self.client.post(reverse("claim_settings"), data), reverse("claim_settings"))
        self.assertEqual((ClaimSettings.get().report_photos, MaintenanceType.objects.filter(name="تكييف").count()), (2, 1))
        self.assertEqual((ClaimSettings.get().max_problems, ClaimSettings.get().kinds), (4, ["quality"]))
        self.assertEqual(sorted(ClaimUrgency.objects.values_list("hours", flat=True)), [9, 9, 9, 200])

    def test_an_alert_switched_off_isnt_sent(self):
        AlertSetting.objects.create(key="claims.new", on=False, text="")
        self.make_claim()
        self.assertEqual(self.notes(self.maint), [])

    def test_the_claims_show_beside_the_item_about_documenting_them(self):
        ClaimSettings.objects.update(evidence_item=self.b)
        self.make_claim()
        self.client.force_login(self.insp)
        url = reverse("entry") + f"?branch={self.branch.pk}&date={self.date}&night=0"
        self.assertEqual(self.client.get(url).context["claim_evidence"], {"item": self.b.pk, "count": 1, "days": 30})
        ClaimSettings.objects.update(evidence_days=1)
        self.assertEqual(self.client.get(url).context["claim_evidence"]["count"], 0)


class OtherOpenItemsTests(ClaimSetup):
    def test_the_departments_items_show_beside_the_claims(self):
        owned.set_item_department(self.a, self.dept.pk)
        ApprovalPolicy.objects.filter(kind="quality").update(owned_route=True)
        role = Role.objects.get(code="maint")
        role.caps = [*role.caps, "dept_items.view"]
        role.save()
        self.save_visit()
        self.approve(self.visit())
        rows = claims.open_items(self.maint, self.branch)
        self.assertEqual([r["what"] for r in rows], [self.a.name])
        self.client.force_login(self.maint)
        self.assertContains(self.client.get(reverse("claims")), "بنود تانية مفتوحة على الصيانة")


class ClaimApiTests(ClaimSetup):
    def test_the_claims_in_the_api(self):
        from ..api_more import data_claims
        from ..permissions import allowed_branches
        c = self.make_claim()
        self.save_visit(**{f"claim_{self.a.pk}": str(c.pk)})
        out = data_claims(allowed_branches(self.maint), user=self.maint)
        self.assertEqual((out["count"], out["results"][0]["equipment"]), (1, "ثلاجة العرض"))
        self.assertEqual(out["results"][0]["moved_in_evaluations"], [])   # maintenance may not open the report here
        self.assertNotIn("settings", out)
        out = data_claims(allowed_branches(self.qm), user=self.qm)
        self.assertEqual(out["results"][0]["moved_in_evaluations"], [self.visit().pk])
        self.assertIn("urgencies", out["settings"])
        self.assertEqual(ClaimEvent.objects.count(), 2)
