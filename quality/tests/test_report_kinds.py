"""The maintenance report, branch visits and night visits."""
import datetime
from decimal import Decimal

from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from ..models import (
    Branch,
    Evaluation,
    Item,
    ItemScope,
    Profile,
)
from .helpers import LoggedIn, legacy, make_item, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class MaintenanceReportTests(LoggedIn):
    """The weekly maintenance report: its own items, one per branch per week, kept apart from quality evaluations
    everywhere, and a reminder from Thursday."""

    def setUp(self):
        from ..models import items_for_type
        self.branch = Branch.objects.create(name="البستان", type="sales")
        self.q = make_item("بند جودة", "10", "س1", 1)
        # made-up maintenance items: 5 for a branch, 3 of them for a bakery too (a real install starts with none)
        for n, (name, score, bakery) in enumerate([("الثلاجات شغالة؟", 9, True), ("الفريزرات شغالة؟", 9, True),
                                                   ("الإضاءة كفاية؟", 6, True), ("الأرضيات سليمة؟", 3, False),
                                                   ("الكراسي سليمة؟", 3, False)]):
            item = make_item(name, score, "الصيانات", n + 10, ("sales", "bakery") if bakery else ("sales",))
            item.kind = "maintenance"
            item.save(update_fields=["kind"])
        self.items = items_for_type("sales", "maintenance")
        self.tuesday = datetime.date(2026, 12, 1)   # week Sat 2026-11-28 .. Fri 2026-12-04

    def post(self, date, rating=2, **extra):
        data = {"report": "maintenance", "branch": self.branch.pk, "date": date.isoformat(), **extra}
        for it in self.items:
            data[f"item_{it.pk}"] = str(rating)
            if rating < 2:
                data.setdefault(f"note_{it.pk}", "ملاحظة")
        return self.client.post(reverse("entry"), data)

    def test_items_by_location_type(self):
        from ..models import items_for_type
        self.assertEqual(Item.objects.filter(kind="maintenance").count(), 5)
        self.assertEqual(len(self.items), 5)                        # every item applies to a branch
        self.assertEqual(len(items_for_type("bakery", "maintenance")), 3)
        self.assertEqual(sum(i.max_score for i in self.items), Decimal("30"))
        self.assertEqual([i.name for i in items_for_type("sales")], ["بند جودة"])   # quality items untouched

    def test_one_report_per_branch_per_week(self):
        self.post(self.tuesday)
        e = Evaluation.objects.get()
        self.assertEqual((e.kind, e.week_start), ("maintenance", datetime.date(2026, 11, 28)))
        self.assertEqual(e.totals()[2], Decimal("100.0"))
        # Thursday of the same week: updates that report, its date stays
        self.post(datetime.date(2026, 12, 3), rating=0)
        e = Evaluation.objects.get()
        self.assertEqual((e.date, e.totals()[2]), (self.tuesday, Decimal("0.0")))
        # the next Saturday is a new week
        self.post(datetime.date(2026, 12, 5))
        self.assertEqual(Evaluation.objects.filter(kind="maintenance").count(), 2)

    def test_entry_page_finds_this_weeks_report(self):
        self.post(self.tuesday)
        page = self.client.get(reverse("entry"), {"report": "maintenance", "branch": self.branch.pk,
                                                  "date": "2026-12-03"})
        self.assertContains(page, "فيه تقرير صيانة محفوظ للفرع ده الأسبوع ده")
        self.assertContains(page, 'name="report" value="maintenance"')
        self.assertContains(page, "الثلاجات شغالة؟")
        self.assertNotContains(page, "بند جودة")

    def test_quality_and_maintenance_same_day_are_separate(self):
        self.post(self.tuesday)
        self.client.post(reverse("entry"), {"branch": self.branch.pk, "date": self.tuesday.isoformat(),
                                            f"item_{self.q.pk}": "1", f"note_{self.q.pk}": "ملاحظة"})
        self.assertEqual(Evaluation.objects.filter(kind="quality").count(), 1)
        self.assertEqual(Evaluation.objects.filter(kind="maintenance").count(), 1)
        quality_list = self.client.get(reverse("list"))
        self.assertEqual(len(quality_list.context["rows"]), 1)
        self.assertEqual(quality_list.context["rows"][0][0].kind, "quality")
        maint_list = self.client.get(reverse("list"), {"report": "maintenance"})
        self.assertEqual([r[0].kind for r in maint_list.context["rows"]], ["maintenance"])
        dash = self.client.get(reverse("dashboard"), {"p": "custom", "from": "2026-11-01", "to": "2026-12-31"})
        self.assertEqual(dash.context["kpi"]["visits"], 1)
        self.assertEqual(dash.context["kpi"]["avg"], Decimal("50.0"))
        dash = self.client.get(reverse("dashboard"), {"p": "custom", "from": "2026-11-01", "to": "2026-12-31",
                                                       "report": "maintenance"})
        self.assertEqual(dash.context["kpi"]["avg"], Decimal("100.0"))

    def test_change_date_and_restore_check_the_week(self):
        self.post(datetime.date(2026, 11, 24))                    # week of Sat 2026-11-21
        first = Evaluation.objects.get()
        self.post(datetime.date(2026, 11, 28))                    # next week
        second = Evaluation.objects.exclude(pk=first.pk).get()
        r = self.client.post(reverse("evaluation_change_date", args=[second.pk]), {"date": "2026-11-25"},
                             follow=True)
        self.assertContains(r, "في نفس الأسبوع")
        self.client.post(reverse("evaluation_change_date", args=[first.pk]), {"date": "2026-11-14"})
        first.refresh_from_db()
        self.assertEqual(first.week_start, datetime.date(2026, 11, 14))
        self.client.post(reverse("evaluation_delete", args=[first.pk]))
        self.post(datetime.date(2026, 11, 19))           # a new report for that week while the old one is in trash
        r = self.client.post(reverse("evaluation_restore", args=[first.pk]), follow=True)
        self.assertContains(r, "في نفس الأسبوع")

    def test_setup_page_has_its_own_items(self):
        page = self.client.get(reverse("setup"), {"report": "maintenance"})
        self.assertEqual(len(page.context["rows"]), 5)
        self.assertNotContains(page, "بند جودة")
        self.client.post(reverse("setup"), {"report": "maintenance", "kind": "items", "type": "bakery",
                                            "text": "هل الشفاط نظيف؟\t5\tالصيانات"})
        new = Item.objects.get(name="هل الشفاط نظيف؟")
        self.assertEqual(new.kind, "maintenance")
        self.assertEqual(len(self.client.get(reverse("setup")).context["rows"]), 1)

    def test_reminder_from_thursday(self):
        from ..models import Notification
        from ..reminders import maintenance_reminder
        insp = User.objects.create_user("insp", password="x")
        Profile.objects.create(user=insp, role="inspector").branches.add(self.branch)
        other = Branch.objects.create(name="النخيل", type="bakery")
        self.assertEqual(maintenance_reminder(self.tuesday, force=True), 0)            # not before Thursday
        self.post(self.tuesday)                                                         # البستان done
        self.assertEqual(maintenance_reminder(datetime.date(2026, 12, 3), force=True), 1)   # admin only
        n = Notification.objects.get()
        self.assertEqual(n.user, self.admin_user)
        self.assertIn("النخيل", n.text)
        self.assertNotIn("البستان", n.text)
        self.assertEqual(maintenance_reminder(datetime.date(2026, 12, 4), force=True), 0)   # once a week
        Evaluation.objects.all().delete()
        maintenance_reminder(datetime.date(2026, 12, 10), force=True)
        self.assertIn("البستان", Notification.objects.get(user=insp).text)
        self.assertNotIn(other.name, Notification.objects.get(user=insp).text)

    def test_api_keeps_quality_by_default(self):
        from .. import api
        self.post(self.tuesday)
        self.assertEqual(api.data_evaluations(Branch.objects.all())["count"], 0)
        res = api.data_evaluations(Branch.objects.all(), report="maintenance")
        self.assertEqual(res["results"][0]["report"], "maintenance")
        self.assertEqual(api.data_items(report="maintenance")["count"], 5)


class BranchVisitTests(LoggedIn):
    """Branch visits: added by branch / operations managers (the «visit» permission), rated 1–3, one per person
    per branch per day, seen only by the author, the managers above them, and those who see everything."""

    def setUp(self):
        from ..models import Role
        from ..permissions import forget_roles
        self.b1 = Branch.objects.create(name="فرع أ", type="sales")
        self.b2 = Branch.objects.create(name="فرع ب", type="sales")
        self.items = []
        for n, name in enumerate(("النظافة", "خدمة العملاء"), 1):
            it = Item.objects.create(name=name, section="الفرع", order=n, kind="visit")
            ItemScope.objects.create(item=it, location_type="sales", max_score=Decimal("1"))
            self.items.append(it)
        make_item("بند جودة", "1", "س", 9)
        admin = Role.objects.get(code="admin")
        self.ops = Role.objects.create(code="ops", name="مدير التشغيل", parent=admin,
                                       caps=legacy(["visit"], "ops", has_team=True), order=9)
        Role.objects.filter(code="branch_manager").update(parent=self.ops)
        forget_roles()
        self.day = timezone.localdate()

    def tearDown(self):
        from ..permissions import forget_roles
        forget_roles()

    def make_user(self, name, role, branches=(), all_branches=False):
        u = User.objects.create_user(name, password="x", first_name=name)
        Profile.objects.create(user=u, role=role, all_branches=all_branches).branches.set(branches)
        return u

    def post_visit(self, user, branch, ratings=(3, 2), notes=None, date=None):
        self.client.force_login(user)
        data = {"report": "visit", "branch": branch.pk, "date": (date or self.day).isoformat()}
        for it, r in zip(self.items, ratings):
            data[f"item_{it.pk}"] = str(r)
            if notes and it.pk in notes:
                data[f"note_{it.pk}"] = notes[it.pk]
        return self.client.post(reverse("entry"), data)

    def test_migration_gives_branch_managers_the_permission(self):
        from ..permissions import can, role_caps
        self.assertIn("report.visit.edit", role_caps("branch_manager"))
        self.assertNotIn("report.visit.edit", role_caps("inspector"))
        bm = self.make_user("bm", "branch_manager", [self.b1])
        self.assertTrue(can(bm, "report.visit.edit"))
        self.assertFalse(can(bm, "report.quality.edit"))

    def test_branch_manager_gets_the_visit_form_only(self):
        bm = self.make_user("bm", "branch_manager", [self.b1])
        self.client.force_login(bm)
        r = self.client.get(reverse("entry") + f"?report=quality&branch={self.b1.pk}")
        self.assertEqual(r.context["report"], "visit")          # no quality evaluation for them
        self.assertEqual(r.context["legends"][0].values, [3, 2, 1])
        self.assertEqual([i.name for _, g in r.context["sections"] for i in g], ["النظافة", "خدمة العملاء"])
        self.assertNotContains(r, "بند جودة")
        self.assertEqual([b.pk for b in r.context["branches"]], [self.b1.pk])
        # someone who neither evaluates nor visits can't open the page
        viewer = self.make_user("v", "viewer")
        self.client.force_login(viewer)
        self.assertEqual(self.client.get(reverse("entry")).status_code, 403)

    def test_rated_out_of_three_and_one_needs_a_note(self):
        bm = self.make_user("bm", "branch_manager", [self.b1])
        r = self.post_visit(bm, self.b1, ratings=(3, 1))
        self.assertEqual(r.status_code, 200)                      # form again with the error
        self.assertFalse(Evaluation.objects.exists())
        self.post_visit(bm, self.b1, ratings=(3, 1), notes={self.items[1].pk: "الكاشير متأخر"})
        e = Evaluation.objects.get()
        self.assertEqual((e.kind, e.created_by), ("visit", bm))
        self.assertEqual(sorted((l.rating, l.out_of) for l in e.lines.all()), [(1, 3), (3, 3)])
        self.assertEqual(e.totals()[2], Decimal("66.7"))         # (1 + 1/3) of 2
        # a rating of 0 isn't on a visit's scale
        self.post_visit(bm, self.b1, ratings=(0, 3))
        self.assertEqual(sorted(l.rating for l in Evaluation.objects.get().lines.all()), [1, 3])

    def test_one_visit_per_person_per_branch_per_day(self):
        bm1 = self.make_user("bm1", "branch_manager", [self.b1])
        bm2 = self.make_user("bm2", "branch_manager", [self.b1])
        self.post_visit(bm1, self.b1, ratings=(3, 3))
        self.post_visit(bm1, self.b1, ratings=(2, 2))              # same day again: updates their own
        self.post_visit(bm2, self.b1, ratings=(3, 3))              # someone else: a visit of their own
        self.assertEqual(Evaluation.objects.filter(kind="visit").count(), 2)
        mine = Evaluation.objects.get(created_by=bm1)
        self.assertEqual(mine.totals()[2], Decimal("66.7"))
        # it doesn't count as (or clash with) the branch's quality evaluation that day
        self.client.force_login(self.admin_user)
        self.assertIsNone(self.client.get(reverse("entry") + f"?branch={self.b1.pk}").context["existing"])

    def test_seen_by_author_their_managers_and_view_all_only(self):
        bm1 = self.make_user("bm1", "branch_manager", [self.b1])
        bm2 = self.make_user("bm2", "branch_manager", [self.b1])
        boss = self.make_user("boss2", "ops")
        inspector = self.make_user("insp", "inspector", [self.b1])
        viewer = self.make_user("viewer", "viewer")
        self.post_visit(bm1, self.b1)
        e = Evaluation.objects.get()
        url = reverse("detail", args=[e.pk])
        for who, sees in ((bm1, True), (boss, True), (viewer, True), (self.admin_user, True),
                          (bm2, False), (inspector, False)):
            self.client.force_login(who)
            self.assertEqual(self.client.get(url).status_code, 200 if sees else 404, who.username)
            listed = self.client.get(reverse("list") + "?report=visit").context["rows"]
            self.assertEqual([row[0].pk for row in listed], [e.pk] if sees else [], who.username)
        # never in the quality list
        self.client.force_login(self.admin_user)
        self.assertEqual(list(self.client.get(reverse("list")).context["rows"]), [])
        # API key: every visit; remote MCP (a signed-in user): the same people as in the app
        from ..api import ApiError, data_evaluation, data_evaluations
        from ..permissions import allowed_branches
        self.assertEqual(data_evaluation(Branch.objects.all(), e.pk, lambda p: p.pk)["report"], "visit")
        for who, sees in ((bm1, True), (boss, True), (viewer, True), (bm2, False), (inspector, False)):
            got = data_evaluations(allowed_branches(who), report="visit", user=who)["results"]
            self.assertEqual([x["id"] for x in got], [e.pk] if sees else [], who.username)
            if not sees:
                with self.assertRaises(ApiError):
                    data_evaluation(allowed_branches(who), e.pk, lambda p: p.pk, user=who)

    def test_detail_shows_the_three_point_scale_and_only_the_author_edits(self):
        bm1 = self.make_user("bm1", "branch_manager", [self.b1])
        boss = self.make_user("boss2", "ops")
        self.post_visit(bm1, self.b1, ratings=(3, 2))
        e = Evaluation.objects.get()
        self.client.force_login(bm1)
        r = self.client.get(reverse("detail", args=[e.pk]))
        self.assertContains(r, "زيارة فرع")
        self.assertEqual([(c["r"], c["n"], c["label"]) for c in r.context["counts"]],
                         [(3, 1, "ممتاز"), (2, 1, "مقبول"), (1, 0, "ضعيف")])
        self.assertTrue(r.context["can_edit"])
        self.client.force_login(boss)
        self.assertFalse(self.client.get(reverse("detail", args=[e.pk])).context["can_edit"])

    def test_visit_items_are_managed_in_their_own_tab(self):
        self.client.post(reverse("setup"), {"kind": "items", "report": "visit", "type": "bakery",
                                            "text": "نظافة المخبز\t1\tالمخبز"})
        self.assertTrue(Item.objects.filter(kind="visit", name="نظافة المخبز").exists())
        r = self.client.get(reverse("setup") + "?report=visit")
        self.assertEqual(r.context["report"], "visit")
        self.assertContains(r, "نظافة المخبز")
        self.assertNotContains(r, "بند جودة")


class NightVisitTests(LoggedIn):
    """The «night visit» box on quality visits: ticked by itself from 8 PM to 3 AM, editable, logged."""

    def setUp(self):
        from unittest import mock
        self.mock = mock
        self.branch = Branch.objects.create(name="فرع ليلي")
        self.item = make_item("بند", "2")

    def at(self, hour):
        tz = timezone.get_current_timezone()
        return datetime.datetime(2026, 12, 4, hour, 30, tzinfo=tz)

    def post(self, **extra):
        return self.client.post(reverse("entry"), {"branch": self.branch.pk, "date": "2026-12-04",
                                                   f"item_{self.item.pk}": "2", **extra})

    def test_night_hours(self):
        from ..models import is_night_time
        self.assertTrue(is_night_time(self.at(20)))
        self.assertTrue(is_night_time(self.at(23)))
        self.assertTrue(is_night_time(self.at(0)))
        self.assertTrue(is_night_time(self.at(2)))
        self.assertFalse(is_night_time(self.at(3)))
        self.assertFalse(is_night_time(self.at(12)))
        self.assertFalse(is_night_time(self.at(19)))

    def test_box_is_kept_as_ticked(self):
        self.post(night_set="1", night="1")
        e = Evaluation.objects.get()
        self.assertTrue(e.night)
        self.post(night_set="1", evaluation=e.pk)   # unticked on an edit of that visit
        e = Evaluation.objects.get()
        self.assertFalse(e.night)
        self.assertEqual(e.changes.first().details[0]["kind"], "night")

    def test_a_day_visit_and_a_night_visit_on_the_same_day(self):
        self.post(night_set="1")
        self.post(night_set="1", night="1")
        self.assertEqual(sorted(Evaluation.objects.values_list("night", flat=True)), [False, True])
        # saving again updates the visit with the same mark, a third one isn't made
        self.post(night_set="1", night="1", notes="تاني")
        self.post(night_set="1", notes="نهار")
        self.assertEqual(Evaluation.objects.count(), 2)
        self.assertEqual(Evaluation.objects.get(night=True).notes, "تاني")
        self.assertEqual(Evaluation.objects.get(night=False).notes, "نهار")

    def test_two_day_visits_are_still_refused(self):
        from django.db import IntegrityError, transaction
        Evaluation.objects.create(branch=self.branch, date=datetime.date(2026, 12, 4))
        with self.assertRaises(IntegrityError), transaction.atomic():
            Evaluation.objects.create(branch=self.branch, date=datetime.date(2026, 12, 4))
        Evaluation.objects.create(branch=self.branch, date=datetime.date(2026, 12, 4), night=True)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Evaluation.objects.create(branch=self.branch, date=datetime.date(2026, 12, 4), night=True)

    def test_a_visit_cant_be_moved_onto_the_other_one(self):
        self.post(night_set="1")
        self.post(night_set="1", night="1")
        day = Evaluation.objects.get(night=False)
        r = self.post(night_set="1", night="1", evaluation=day.pk)   # ticked on the day visit
        self.assertContains(r, "فيه زيارة ليلية تانية")
        self.assertFalse(Evaluation.objects.get(pk=day.pk).night)
        self.client.post(reverse("evaluation_night", args=[day.pk]), {"night": "1"})
        self.assertFalse(Evaluation.objects.get(pk=day.pk).night)
        self.assertEqual(Evaluation.objects.count(), 2)

    def test_the_form_opens_the_visit_by_its_mark(self):
        self.post(night_set="1", notes="نهار")
        self.post(night_set="1", night="1", notes="ليل")
        day, night = Evaluation.objects.get(night=False), Evaluation.objects.get(night=True)
        q = {"branch": self.branch.pk, "date": "2026-12-04"}
        self.assertEqual(self.client.get(reverse("entry"), {**q, "night": "1"}).context["existing"], night)
        r = self.client.get(reverse("entry"), {**q, "night": "0"})
        self.assertEqual(r.context["existing"], day)
        self.assertEqual(r.context["other"], night)
        with self.mock.patch("django.utils.timezone.now", return_value=self.at(22)):
            self.assertEqual(self.client.get(reverse("entry"), q).context["existing"], night)
        # the visit page's «edit» opens the same visit
        self.assertContains(self.client.get(reverse("detail", args=[night.pk])), "&night=1")

    def test_a_saved_night_visit_offers_a_new_day_visit(self):
        self.post(night_set="1", night="1")
        q = {"branch": self.branch.pk, "date": "2026-12-04"}
        with self.mock.patch("django.utils.timezone.now", return_value=self.at(22)):
            r = self.client.get(reverse("entry"), q)
        self.assertTrue(r.context["existing"].night)
        self.assertContains(r, "&night=0\">+ اعمل زيارة نهارية جديدة")
        r = self.client.get(reverse("entry"), {**q, "night": "0"})   # where the box / the link go
        self.assertIsNone(r.context["existing"])
        self.post(night_set="1", evaluation="")
        self.assertEqual(sorted(Evaluation.objects.values_list("night", flat=True)), [False, True])

    def test_restoring_or_moving_a_day_onto_a_night_visit(self):
        self.post(night_set="1")
        day = Evaluation.objects.get()
        night = Evaluation.objects.create(branch=self.branch, date=datetime.date(2026, 12, 5), night=True)
        self.assertIsNone(day.clashes(datetime.date(2026, 12, 5)))
        self.assertEqual(day.clashes(datetime.date(2026, 12, 5), night=True), night)

    def test_without_the_box_a_new_visit_follows_the_clock(self):
        with self.mock.patch("django.utils.timezone.now", return_value=self.at(22)):
            self.post()
        self.assertTrue(Evaluation.objects.get().night)
        Evaluation.objects.all().delete()
        with self.mock.patch("django.utils.timezone.now", return_value=self.at(11)):
            self.post()
        self.assertFalse(Evaluation.objects.get().night)

    def test_form_ticks_the_box_at_night(self):
        with self.mock.patch("django.utils.timezone.now", return_value=self.at(21)):
            r = self.client.get(reverse("entry"))
        self.assertContains(r, 'name="night" id="night" value="1" checked')
        with self.mock.patch("django.utils.timezone.now", return_value=self.at(10)):
            r = self.client.get(reverse("entry"))
        self.assertNotContains(r, 'value="1" checked data-auto')

    def test_toggle_on_the_visit_page_and_filter(self):
        self.post(night_set="1")
        e = Evaluation.objects.get()
        self.client.post(reverse("evaluation_night", args=[e.pk]), {"night": "1"})
        e.refresh_from_db()
        self.assertTrue(e.night)
        self.assertContains(self.client.get(reverse("detail", args=[e.pk])), "زيارة ليلية")
        self.assertContains(self.client.get(reverse("list") + "?night=1"), "فرع ليلي")
        self.assertNotContains(self.client.get(reverse("list") + "?night=0"), "🌙 ليلية")

    def test_command_marks_a_day(self):
        from io import StringIO

        from django.core.management import call_command
        self.post(night_set="1")
        call_command("mark_night_visits", "--date", "2026-12-04", "--dry-run", stdout=StringIO())
        self.assertFalse(Evaluation.objects.get().night)
        call_command("mark_night_visits", "--date", "2026-12-04", stdout=StringIO())
        e = Evaluation.objects.get()
        self.assertTrue(e.night)
        self.assertEqual(e.changes.first().details[0]["kind"], "night")
