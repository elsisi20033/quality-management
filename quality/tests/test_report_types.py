"""Report types added in the settings, critical items and readings."""
import datetime
from decimal import Decimal
from unittest import mock

from django.contrib.auth.models import User
from django.db import IntegrityError
from django.urls import reverse

from ..models import (
    Branch,
    Evaluation,
    Item,
    ItemScope,
    Profile,
)
from .helpers import ApprovalSetup, LoggedIn, _jpeg, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class ReportTypeTests(LoggedIn):
    """Report types added from «الفروع والبنود»: scored or a checklist (done / not done), daily / weekly / per
    person, seen by branch or by the author's chain, filled in by a permission or by chosen jobs."""

    def setUp(self):
        self.branch = Branch.objects.create(name="فرع 1", type="sales")
        self.day = datetime.date(2026, 12, 1)

    def add_type(self, **fields):
        from ..models import ReportType
        data = {"kind": "rtype_save", "name": "فتح الفرع", "icon": "☑️", "mode": "checklist", "period": "day",
                "audience": "branch", **fields}
        self.client.post(reverse("setup"), data)
        return ReportType.objects.get(name=data["name"])

    def add_items(self, t, text="الإضاءة\tالفتح\nالأرضية نضيفة\tالنظافة\nالكاشير جاهز"):
        self.client.post(reverse("setup"), {"kind": "items", "report": t.key, "type": "sales", "text": text})
        return list(Item.objects.filter(kind=t.key).order_by("order"))

    def fill(self, t, items, values, date=None, **extra):
        data = {"report": t.key, "branch": self.branch.pk, "date": (date or self.day).isoformat(), **extra}
        for it, v in zip(items, values):
            data[f"item_{it.pk}"] = str(v)
        return self.client.post(reverse("entry"), data)

    def test_report_types_can_be_put_in_any_order(self):
        from ..models import ReportType, report_types
        t = self.add_type()
        ids = {k: str(v.pk) for k, v in report_types().items()}
        order = [t.key, "visit", "quality", "maintenance"]
        self.client.post(reverse("setup"), {"kind": "rtype_order", "ids": [ids[k] for k in order]})
        self.assertEqual(list(report_types()), order)
        self.assertEqual(list(ReportType.objects.values_list("key", flat=True)), order)
        page = self.client.get(reverse("setup")).content.decode()
        self.assertLess(page.index("فتح الفرع"), page.index("زيارات الفروع"))
        # one left out keeps its place at the end; a new one goes last
        self.client.post(reverse("setup"), {"kind": "rtype_order", "ids": [ids["quality"], ids["visit"]]})
        self.assertEqual(list(report_types()), ["quality", "visit", t.key, "maintenance"])
        self.add_type(name="جديد")
        self.assertEqual(list(report_types())[-1], ReportType.objects.get(name="جديد").key)

    def test_the_three_reports_are_report_types(self):
        from ..models import report_types
        types = report_types()
        self.assertEqual(list(types)[:3], ["quality", "maintenance", "visit"])
        self.assertTrue(types["maintenance"].weekly and types["visit"].per_person and types["visit"].by_chain)
        self.assertTrue(all(types[k].builtin for k in ("quality", "maintenance", "visit")))
        r = self.client.get(reverse("setup"))
        self.assertContains(r, "＋ تقرير جديد")
        self.assertContains(r, "زيارات الفروع")

    def test_list_shows_report_whose_author_was_deleted(self):
        # a visit report keeps its row when the person who wrote it is deleted (created_by becomes empty):
        # the list must still open and show «-» for the author, not fail with a server error
        Evaluation.objects.create(branch=self.branch, date=self.day, kind="visit", created_by=None)
        r = self.client.get(reverse("list") + "?report=visit")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "👤 -")

    def test_checklist_report_end_to_end(self):
        t = self.add_type()
        self.assertTrue(t.key.startswith("r") and t.checklist and not t.builtin)
        items = self.add_items(t)   # pasted without scores
        self.assertEqual([i.name for i in items], ["الإضاءة", "الأرضية نضيفة", "الكاشير جاهز"])
        r = self.client.get(reverse("setup") + f"?report={t.key}")
        self.assertContains(r, 'class="mx-chk"')
        self.assertNotContains(r, 'value="مطابق / جزئي / غير مطابق"')   # only the two-option scales on a checklist
        r = self.client.get(reverse("entry") + f"?report={t.key}&branch={self.branch.pk}&date={self.day}")
        self.assertEqual(r.context["report"], t.key)
        self.assertContains(r, "data-checklist")
        self.assertContains(r, "لم يتم")
        self.assertNotContains(r, "الدرجة العظمى")
        # «not done» needs no note
        r = self.fill(t, items, (1, 0, 1))
        e = Evaluation.objects.get(kind=t.key)
        self.assertRedirects(r, reverse("detail", args=[e.pk]), fetch_redirect_response=False)
        self.assertEqual(e.totals()[2], Decimal("66.7"))
        self.assertEqual([(l.label, l.problem) for l in e.lines.order_by("id")],
                         [("تم", False), ("لم يتم", True), ("تم", False)])
        r = self.client.get(reverse("detail", args=[e.pk]))
        self.assertContains(r, "تشيك ليست")
        self.assertContains(r, "تم 2 من 3")
        r = self.client.get(reverse("list") + f"?report={t.key}")
        self.assertEqual([row[0].pk for row in r.context["rows"]], [e.pk])
        self.assertContains(r, "فتح الفرع")
        # a second save on the same day updates it (once per branch per day)
        self.fill(t, items, (1, 1, 1))
        self.assertEqual(Evaluation.objects.filter(kind=t.key).count(), 1)
        self.assertEqual(Evaluation.objects.get(kind=t.key).totals()[2], Decimal("100.0"))
        for url in (reverse("dashboard") + f"?report={t.key}", reverse("report_pdf") + f"?report={t.key}",
                    reverse("report_xlsx") + f"?report={t.key}", reverse("approval_settings") + f"?report={t.key}"):
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_scored_weekly_report(self):
        t = self.add_type(name="جرد أسبوعي", mode="scored", period="week")
        items = self.add_items(t, "عد الخزنة\t5\tالخزنة\nالمخزون\t3\tالمخزن")
        self.assertEqual(ItemScope.objects.get(item=items[0]).max_score, Decimal("5"))
        r = self.fill(t, items, (2, 1), **{f"note_{items[1].pk}": "ناقص"})
        self.assertEqual(r.status_code, 302)
        e = Evaluation.objects.get(kind=t.key)
        self.assertIsNotNone(e.week_start)
        # a scored problem still needs a note
        r = self.fill(t, items, (2, 0), date=self.day + datetime.timedelta(days=1))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "محتاج ملاحظة")
        # the same week: the same report
        self.fill(t, items, (2, 2), date=self.day + datetime.timedelta(days=1))
        self.assertEqual(Evaluation.objects.filter(kind=t.key).count(), 1)

    def test_chosen_jobs_fill_it_and_only_the_chain_sees_it(self):
        t = self.add_type(name="تسليم شيفت", audience="chain", period="person", like="visit")
        items = self.add_items(t, "الخزنة\tالتسليم")
        bm = User.objects.create_user("bm", password="x")
        Profile.objects.create(user=bm, role="branch_manager").branches.set([self.branch])
        insp = User.objects.create_user("insp", password="x")
        Profile.objects.create(user=insp, role="inspector").branches.set([self.branch])
        self.client.force_login(insp)
        r = self.client.get(reverse("entry") + f"?report={t.key}")
        self.assertNotEqual(r.context["report"], t.key)      # inspectors don't fill it in
        self.client.force_login(bm)
        r = self.client.get(reverse("entry") + f"?report={t.key}&branch={self.branch.pk}")
        self.assertEqual(r.context["report"], t.key)
        self.fill(t, items, (1,))
        e = Evaluation.objects.get(kind=t.key)
        self.assertEqual(e.created_by, bm)
        # the inspector sees the branch but not this report (seen by its author's chain only)
        self.client.force_login(insp)
        self.assertEqual(self.client.get(reverse("detail", args=[e.pk])).status_code, 404)
        self.client.force_login(self.admin_user)
        self.assertEqual(self.client.get(reverse("detail", args=[e.pk])).status_code, 200)

    def test_new_type_takes_the_chosen_reports_permissions(self):
        from ..models import Role
        from ..permissions import forget_roles, role_caps
        t = self.add_type(name="س", like="visit")
        forget_roles()
        self.assertIn(f"report.{t.key}.edit", role_caps("branch_manager"))
        self.assertNotIn(f"report.{t.key}.edit", role_caps("inspector"))
        q = self.add_type(name="ج")   # like the quality report by default
        forget_roles()
        self.assertIn(f"report.{q.key}.edit", role_caps("inspector"))
        self.assertIn(f"report.{q.key}.approve", role_caps("quality_manager"))
        # deleted: its boxes go from every job
        self.client.post(reverse("setup"), {"kind": "rtype_delete", "id": q.pk})
        self.assertFalse(any(c.startswith(f"report.{q.key}.") for r in Role.objects.all() for c in r.caps))

    def test_stop_and_delete(self):
        from ..models import ReportType
        t = self.add_type()
        items = self.add_items(t)
        self.fill(t, items, (1, 1, 1))
        # with reports it can't be deleted, only stopped
        self.client.post(reverse("setup"), {"kind": "rtype_delete", "id": t.pk})
        self.assertTrue(ReportType.objects.filter(pk=t.pk).exists())
        self.client.post(reverse("setup"), {"kind": "rtype_save", "id": t.pk, "name": t.name, "mode": "checklist",
                                            "period": "day", "audience": "branch"})
        t.refresh_from_db()
        self.assertFalse(t.active)
        r = self.client.get(reverse("entry") + f"?report={t.key}")
        self.assertNotEqual(r.context["report"], t.key)        # no new reports
        self.assertEqual(self.client.get(reverse("list") + f"?report={t.key}").context["report"], t.key)
        # without reports it goes, with its items
        Evaluation.all_objects.filter(kind=t.key).delete()
        self.client.post(reverse("setup"), {"kind": "rtype_delete", "id": t.pk})
        self.assertFalse(ReportType.objects.filter(pk=t.pk).exists())
        self.assertFalse(Item.objects.filter(kind=t.key).exists())

    def test_builtin_keeps_its_rules(self):
        from ..models import ReportType
        q = ReportType.objects.get(key="quality")
        self.client.post(reverse("setup"), {"kind": "rtype_save", "id": q.pk, "key": "quality", "name": "زيارة الجودة",
                                            "icon": "⭐", "mode": "checklist", "period": "week"})
        q.refresh_from_db()
        self.assertEqual((q.name, q.icon, q.mode, q.period, q.active), ("زيارة الجودة", "⭐", "scored", "day", True))
        r = self.client.get(reverse("list"))
        self.assertContains(r, "زيارة الجودة")
        self.client.post(reverse("setup"), {"kind": "rtype_delete", "id": q.pk})
        self.assertTrue(ReportType.objects.filter(pk=q.pk).exists())

    def test_delete_builtin_visit(self):
        """The branch visit (and maintenance) can be deleted while it has no reports, and stays gone."""
        from ..models import ReportType, forget_report_types, report_types
        v = ReportType.objects.get(key="visit")
        Item.objects.create(kind="visit", name="بند زيارة")
        self.assertContains(self.client.get(reverse("setup") + "?report=visit"), "مسح التقرير")
        self.client.post(reverse("setup"), {"kind": "rtype_delete", "id": v.pk})
        self.assertFalse(ReportType.objects.filter(key="visit").exists())
        self.assertFalse(Item.objects.filter(kind="visit").exists())
        forget_report_types()
        self.assertNotIn("visit", report_types())
        for name in ("dashboard", "list", "entry", "setup", "team"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        self.assertEqual(self.client.get(reverse("list") + "?report=visit").status_code, 200)

    def test_api_lists_report_types(self):
        from ..models import ApiToken
        t = self.add_type()
        _, raw = ApiToken.issue("k", self.admin_user)
        self.client.logout()
        r = self.client.get("/api/v1/", HTTP_AUTHORIZATION=f"Bearer {raw}")
        self.assertIn(t.key, [x["key"] for x in r.json()["report_types"]])

    def test_chain_report_is_made_once_and_never_shows_a_peers_report(self):
        """A chain-only report (day or week) is made once per branch and period, whoever makes it. It stays
        hidden from a peer on the same branch: they are told it was made, and can neither read nor rewrite it."""
        from ..models import forget_report_types
        for period in ("day", "week"):
            self.client.force_login(self.admin_user)
            t = self.add_type(name=f"سلسلة {period}", audience="chain", period=period, like="visit")
            items = self.add_items(t, "بند\tقسم")
            a = User.objects.create_user(f"pa_{period}", password="x")
            Profile.objects.create(user=a, role="branch_manager").branches.set([self.branch])
            b = User.objects.create_user(f"pb_{period}", password="x")
            Profile.objects.create(user=b, role="branch_manager").branches.set([self.branch])
            self.client.force_login(a)
            self.fill(t, items, (0,), notes="TOP-NOTE-A", **{f"note_{items[0].pk}": "LINE-NOTE-A"})
            mine = Evaluation.objects.get(kind=t.key)
            self.client.force_login(b)
            page = self.client.get(reverse("entry"), {"report": t.key, "branch": self.branch.pk,
                                                       "date": self.day.isoformat()}, follow=True)
            self.assertContains(page, "بيتعمل مرة واحدة بس")
            self.assertIsNone(page.context["branch"])
            self.assertNotContains(page, "TOP-NOTE-A")
            self.assertNotContains(page, "LINE-NOTE-A")
            self.fill(t, items, (1,), notes="TOP-B")
            mine.refresh_from_db()
            self.assertEqual((mine.notes, mine.updated_by), ("TOP-NOTE-A", a))
            self.assertEqual(Evaluation.objects.filter(kind=t.key).count(), 1)
            # the next day / week is open to them, and changing the period in the settings changes the rule
            self.fill(t, items, (1,), date=self.day + datetime.timedelta(days=7))
            self.assertEqual(Evaluation.objects.filter(kind=t.key, created_by=b).count(), 1)
            type(t).objects.filter(pk=t.pk).update(period="person")
            forget_report_types()
            self.fill(t, items, (1,))
            self.assertEqual(Evaluation.objects.filter(kind=t.key, date=self.day).count(), 2)

    def test_two_people_saving_at_the_same_moment_make_one_report(self):
        """Both passed the page's check before either saved: the save itself checks again and refuses the second."""
        t = self.add_type(audience="chain")
        items = self.add_items(t, "بند\tقسم")
        self.fill(t, items, (1,))
        other = User.objects.create_superuser("second", password="x")
        self.client.force_login(other)
        with mock.patch("quality.views.entry_page._taken", return_value=False), self.assertRaises(IntegrityError):
            self.fill(t, items, (1,))
        self.assertEqual(Evaluation.objects.filter(kind=t.key).count(), 1)


class CriticalItemTests(ApprovalSetup):
    """A «حرج» item rated 0: the operations manager is told at once, before the approval, and may see that item."""

    def setUp(self):
        super().setUp()
        Item.objects.filter(pk=self.a.pk).update(critical=True)

    def alerts(self, user):
        return [t for t in self.notes(user) if "بند حرج" in t]

    def test_ops_told_at_once_and_sees_the_item(self):
        self.save_visit(ra=0)
        e = self.visit()
        self.assertEqual(e.status, "pending")                 # not approved yet …
        self.assertEqual(len(self.alerts(self.ops)), 1)       # … and operations already knows
        self.assertIn("نظافة الثلاجة", self.alerts(self.ops)[0])
        self.assertEqual(self.alerts(self.bm), [])
        line = e.lines.get(item=self.a)
        self.assertTrue(line.critical and line.critical_sent)
        self.client.force_login(self.ops)
        self.assertEqual(self.client.get(reverse("detail", args=[e.pk])).status_code, 404)   # the report: not yet
        page = self.client.get(reverse("critical_line", args=[line.pk]))
        self.assertContains(page, "مش نضيفة")
        photo = line.photos.get()
        self.assertEqual(self.client.get(photo.image.url).status_code, 200)
        other = line.evaluation.lines.exclude(pk=line.pk).first()
        self.assertEqual(self.client.get(reverse("critical_line", args=[other.pk])).status_code, 404)
        self.client.force_login(self.insp)                    # whoever may open the report goes to it
        self.assertRedirects(self.client.get(reverse("critical_line", args=[line.pk])),
                             reverse("detail", args=[e.pk]) + f"#line-{line.pk}", fetch_redirect_response=False)

    def test_once_and_again_after_a_fix(self):
        self.save_visit(ra=0)
        self.save_visit(ra=0)
        self.assertEqual(len(self.alerts(self.ops)), 1)
        self.save_visit(ra=2)
        self.save_visit(ra=0)
        self.assertEqual(len(self.alerts(self.ops)), 2)

    def test_not_for_a_partial_rating_or_a_normal_item(self):
        self.save_visit(ra=1, rb=0)
        self.assertEqual(self.alerts(self.ops), [])

    def test_set_from_the_items_page(self):
        self.client.force_login(self.qm)
        self.client.post(reverse("setup"), {"kind": "matrix", "ids": [self.b.pk], f"more_{self.b.pk}": "1",
                                            f"critical_{self.b.pk}": "1", f"min_{self.b.pk}": "",
                                            f"max_{self.b.pk}": "5", f"unit_{self.b.pk}": "°م"})
        self.b.refresh_from_db()
        self.assertTrue(self.b.critical)
        self.assertEqual((self.b.min_value, self.b.max_value, self.b.unit), (None, Decimal("5"), "°م"))
        self.client.post(reverse("setup"), {"kind": "matrix", "ids": [self.b.pk], f"more_{self.b.pk}": "1",
                                            f"min_{self.b.pk}": "9", f"max_{self.b.pk}": "5"})
        self.b.refresh_from_db()
        self.assertFalse(self.b.critical)
        self.assertEqual(self.b.min_value, None)              # min > max: not saved


class ReadingTests(ApprovalSetup):
    """A reading item: the inspector types the number, the rating follows from the allowed range."""

    def setUp(self):
        super().setUp()
        Item.objects.filter(pk=self.b.pk).update(min_value=Decimal("0"), max_value=Decimal("5"), unit="°م",
                                                 critical=True)

    def post(self, value, **extra):
        self.client.force_login(self.insp)
        data = {"branch": self.branch.pk, "date": self.date.isoformat(), f"item_{self.a.pk}": "2",
                f"value_{self.b.pk}": value, f"item_{self.b.pk}": "2", "night_set": "1", **extra}   # a day visit
        return self.client.post(reverse("entry"), data)

    def line(self):
        return Evaluation.objects.get(date=self.date).lines.get(item=self.b)

    def test_inside_is_the_top_rating(self):
        self.post("4.5")
        l = self.line()
        self.assertEqual((l.value, l.rating, l.problem), (Decimal("4.5"), 2, False))
        self.assertEqual((l.min_value, l.max_value, l.unit), (Decimal("0"), Decimal("5"), "°م"))

    def test_outside_is_zero_whatever_the_phone_sent_and_needs_no_note(self):
        r = self.post("٧٫٢", **{f"photo_{self.b.pk}": _jpeg()})   # Arabic digits; the phone claimed 2
        self.assertEqual(r.status_code, 302)
        l = self.line()
        self.assertEqual((l.value, l.rating, l.problem), (Decimal("7.2"), 0, True))
        alert = [t for t in self.notes(self.ops) if "بند حرج" in t]
        self.assertIn("\u20667.2\u2069 °م", alert[0])   # the number kept left-to-right

    def test_missing_or_not_a_number(self):
        r = self.post("")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Evaluation.objects.filter(date=self.date).exists())
        r = self.post("سقعة")
        self.assertContains(r, "اكتب القراءة رقم")

    def test_negative_and_shown_back_on_the_form(self):
        Item.objects.filter(pk=self.b.pk).update(min_value=None, max_value=Decimal("-18"))
        self.post("-20")
        self.assertEqual(self.line().rating, 2)
        self.client.force_login(self.insp)
        html = self.client.get(reverse("entry") + f"?branch={self.branch.pk}&date={self.date.isoformat()}"
                               "&night=0").content.decode()
        self.assertIn('value="-20"', html)
        self.assertIn("data-reading", html)

    def test_readings_page(self):
        self.post("3")
        self.post("8", date=(self.date - datetime.timedelta(days=1)).isoformat(), **{f"photo_{self.b.pk}": _jpeg()})
        Evaluation.objects.update(status="closed")   # approved: everyone who sees the branch sees them
        self.client.force_login(self.bm)
        r = self.client.get(reverse("readings"))
        self.assertEqual(r.status_code, 200)
        p = r.context["panels"][0]
        self.assertEqual((p["count"], p["out"]), (2, 1))
        self.assertEqual(r.context["out_pct"], 50)
        self.assertContains(r, "<svg")
        self.assertContains(r, "\u20668\u2069 °م")   # the last reading, in the panel's title
