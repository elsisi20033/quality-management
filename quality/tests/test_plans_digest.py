"""Due times, the visit plan, the item analysis and the weekly report."""
import datetime
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from ..models import (
    Branch,
    Evaluation,
    Item,
    ItemScope,
    Profile,
)
from .helpers import TMP_MEDIA, LoggedIn, legacy, make_item, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class PlansDueDigestTests(LoggedIn):
    """Due times and their alerts, the weekly visit plan, the item analysis and the weekly report for management."""

    def setUp(self):
        from ..models import ReportType
        self.a = Branch.objects.create(name="البستان", type="sales")
        self.b = Branch.objects.create(name="النخيل", type="sales")
        self.item1 = make_item("نظافة الأرضية", 2, "النظافة")
        self.item2 = make_item("حرارة الثلاجة", 2, "السلامة")
        self.qm = self.user("qm", "quality_manager")
        self.insp = self.user("insp", "inspector", [self.a])
        self.t = ReportType.objects.create(key="r9", name="فتح الفرع", mode="checklist", period="day",
                                           due_time=datetime.time(12, 0), order=9)
        from ..permissions import copy_report_caps
        copy_report_caps("quality", "r9")
        it = Item.objects.create(name="الإضاءة", kind="r9")
        ItemScope.objects.create(item=it, location_type="sales", max_score=1)

    def user(self, name, role, branches=()):
        u = User.objects.create_user(name, password="x", first_name=name)
        Profile.objects.create(user=u, role=role).branches.set(branches)
        return u

    def at(self, day, hour, minute=0):
        return timezone.make_aware(datetime.datetime.combine(day, datetime.time(hour, minute)))

    def texts(self, user):
        from ..models import Notification
        return [n.text for n in Notification.objects.filter(user=user)]

    # ---------- due times ----------

    def test_daily_due_tells_supervisor_and_manager_once(self):
        from ..reminders import due_reminders
        day = datetime.date(2026, 12, 1)
        self.assertEqual(due_reminders(self.at(day, 11), force=True), 0)          # before 12:00
        Evaluation.objects.create(branch=self.a, date=day, kind="r9", created_by=self.insp)
        self.assertGreater(due_reminders(self.at(day, 12, 30), force=True), 0)
        self.assertEqual(self.texts(self.insp), [])                                 # their branch is done
        self.assertIn("النخيل", self.texts(self.qm)[0])                               # nobody assigned to النخيل
        self.assertEqual(due_reminders(self.at(day, 18), force=True), 0)           # once a day
        nxt = day + datetime.timedelta(days=1)
        due_reminders(self.at(nxt, 13), force=True)
        mine = self.texts(self.insp)
        self.assertEqual(len(mine), 1)
        self.assertIn("البستان", mine[0])
        self.assertNotIn("النخيل", mine[0])
        self.assertIn("«فتح الفرع» النهارده", mine[0])
        self.assertIn("البستان", self.texts(self.qm)[0])                         # the supervisor's manager

    def test_due_days_and_no_time(self):
        from ..reminders import due_reminders
        self.t.due_days = [5]   # Saturdays only
        self.t.save()
        self.assertEqual(due_reminders(self.at(datetime.date(2026, 12, 1), 13), force=True), 0)
        self.assertGreater(due_reminders(self.at(datetime.date(2026, 12, 5), 13), force=True), 0)
        self.t.due_time = None
        self.t.save()
        self.assertIsNone(self.t.due_at(datetime.date(2026, 12, 12)))

    def test_weekly_due_day(self):
        from ..models import ReportType
        m = ReportType.objects.get(key="maintenance")
        self.assertEqual((m.due_time, m.due_days), (datetime.time(9, 0), [3]))   # Thursday, from the migration
        self.assertEqual(m.due_at(datetime.date(2026, 11, 29)), self.at(datetime.date(2026, 12, 3), 9))
        self.assertEqual(m.due_label(), "يوم الخميس الساعة 09:00")

    def test_dashboard_lists_branches_not_done(self):
        self.t.due_time = datetime.time(0, 0)
        self.t.save()
        Evaluation.objects.create(branch=self.a, date=timezone.localdate(), kind="r9", created_by=self.insp)
        r = self.client.get(reverse("dashboard"))
        self.assertContains(r, "الفروع اللي لسه معملتش")
        due = [d for d in r.context["due"] if d["t"].key == "r9"][0]
        self.assertEqual([b.name for b in due["missing"]], ["النخيل"])
        self.assertTrue(due["late"])

    def test_dashboard_panel_needs_due_watch(self):
        from ..permissions import role_caps
        self.assertTrue({"inspector", "quality_manager", "admin"} <= {c for c in ("inspector", "quality_manager",
                         "admin", "branch_manager", "viewer") if "due_watch.view" in role_caps(c)})
        self.assertNotIn("due_watch.view", role_caps("branch_manager"))
        self.t.due_time = datetime.time(0, 0)
        self.t.save()
        bm = self.user("bm", "branch_manager", [self.a])
        self.client.force_login(bm)
        r = self.client.get(reverse("dashboard"))
        self.assertNotContains(r, "الفروع اللي لسه معملتش")
        self.assertEqual(r.context["due"], [])
        bm.profile.caps = legacy(["visit", "capa", "due_watch"])     # ticked on their user page
        bm.profile.save()
        self.assertContains(self.client.get(reverse("dashboard")), "الفروع اللي لسه معملتش")
        self.client.force_login(self.insp)
        self.assertContains(self.client.get(reverse("dashboard")), "الفروع اللي لسه معملتش")

    def test_manager_without_due_watch_not_told(self):
        from ..reminders import due_reminders
        self.qm.profile.caps = legacy(["evaluate", "view_all", "approve"])   # due_watch unticked
        self.qm.profile.save()
        day = datetime.date(2026, 12, 9)      # a day no other test sends (sent rounds are kept per process)
        due_reminders(self.at(day, 13), force=True)
        self.assertIn("البستان", self.texts(self.insp)[0])     # the one who fills it in is still told
        self.assertTrue(all("البستان" not in t for t in self.texts(self.qm)))

    def test_due_time_saved_from_setup(self):
        from ..models import ReportType
        m = ReportType.objects.get(key="maintenance")
        self.client.post(reverse("setup"), {"kind": "rtype_save", "id": m.pk, "key": "maintenance",
                                            "report": "maintenance", "name": m.name, "icon": m.icon,
                                            "due_time": "10:30", "due_day": "4"})
        m.refresh_from_db()
        self.assertEqual((m.due_time, m.due_days), (datetime.time(10, 30), [4]))
        self.client.post(reverse("setup"), {"kind": "rtype_save", "id": self.t.pk, "key": "r9", "report": "r9",
                                            "name": "فتح الفرع", "icon": "☑️", "mode": "checklist", "period": "day",
                                            "audience": "branch", "active": "on",
                                            "due_time": "", "due_days": ["5", "6"]})
        self.t.refresh_from_db()
        self.assertIsNone(self.t.due_time)
        self.assertEqual(self.t.due_days, [5, 6])
        self.assertContains(self.client.get(reverse("setup") + "?report=maintenance"), "معاد التقرير")

    # ---------- visit plan ----------

    def test_plan_add_status_missed_copy_delete(self):
        from ..models import PlannedVisit
        from ..reminders import missed_plans
        self.client.force_login(self.qm)
        week = datetime.date(2026, 11, 21)   # a past week (Saturday)
        r = self.client.get(reverse("plan") + f"?week={week}")
        self.assertContains(r, "insp")
        self.client.post(reverse("plan"), {"week": week, "who": self.insp.pk, "report": "quality",
                                           "day": ["0", "3"], "branch": [self.a.pk, self.b.pk]})
        plans = list(PlannedVisit.objects.order_by("date"))
        self.assertEqual([(p.date, p.branch) for p in plans],
                         [(week, self.a), (week + datetime.timedelta(days=3), self.a)])   # النخيل isn't his
        self.assertIn("البستان", self.texts(self.insp)[0])
        # one report on the first day: it counts for one planned visit only
        Evaluation.objects.create(branch=self.a, date=week, kind="quality", created_by=self.insp)
        r = self.client.get(reverse("plan") + f"?week={week}")
        self.assertEqual(r.context["total"]["done"], 1)
        self.assertEqual(r.context["total"]["missed"], 1)
        self.assertEqual(missed_plans(today=datetime.date(2026, 11, 26), force=True), 2)   # supervisor + planner
        self.assertTrue(any("متعملتش" in t for t in self.texts(self.insp)))
        self.assertEqual(missed_plans(today=datetime.date(2026, 11, 27), force=True), 0)   # once
        # copy to the next week
        self.client.post(reverse("plan"), {"week": week + datetime.timedelta(days=7), "kind": "copy"})
        self.assertEqual(PlannedVisit.objects.filter(date__gte=week + datetime.timedelta(days=7)).count(), 2)
        p = PlannedVisit.objects.latest("pk")
        self.client.post(reverse("plan"), {"week": week, "kind": "delete", "id": p.pk})
        self.assertFalse(PlannedVisit.objects.filter(pk=p.pk).exists())

    def test_plan_supervisor_sees_own_only(self):
        from ..models import PlannedVisit
        PlannedVisit.objects.create(date=timezone.localdate(), branch=self.a, assignee=self.insp,
                                    planned_by=self.qm)
        self.client.force_login(self.insp)
        r = self.client.get(reverse("plan"))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.context["planner"])
        self.assertContains(r, "البستان")
        self.assertEqual(self.client.post(reverse("plan"), {"kind": "copy"}).status_code, 403)
        self.assertContains(self.client.get(reverse("entry")), "زياراتك المخططة النهارده")
        viewer = self.user("v", "viewer")
        self.client.force_login(viewer)
        self.assertEqual(self.client.get(reverse("plan")).status_code, 403)

    # ---------- item analysis ----------

    def rate(self, branch, day, r1, r2):
        data = {"branch": branch.pk, "date": day.isoformat(), f"item_{self.item1.pk}": r1,
                f"item_{self.item2.pk}": r2}
        for item, r in ((self.item1, r1), (self.item2, r2)):
            if r < 2:
                data[f"note_{item.pk}"] = "ملاحظة"
        self.client.post(reverse("entry"), data)

    def test_item_analysis(self):
        today = timezone.localdate()
        self.rate(self.a, today - datetime.timedelta(days=40), 0, 2)
        self.rate(self.a, today - datetime.timedelta(days=3), 0, 1)
        self.rate(self.b, today - datetime.timedelta(days=3), 2, 2)
        r = self.client.get(reverse("analysis"))
        top = r.context["top"]
        self.assertEqual([it["label"] for it in top][:1], [self.item1.label])
        self.assertEqual(top[0]["all"]["bad"], 2)
        self.assertEqual([b.name for b in r.context["branches"]], ["البستان", "النخيل"])
        self.assertEqual([c["pct"] for c in top[0]["cells"]], [Decimal("0.0"), Decimal("100.0")])
        self.assertEqual(r.context["sel"]["key"], top[0]["key"])
        self.assertEqual(r.context["compare"][0]["branch"], self.a)                     # weakest first
        r = self.client.get(reverse("analysis") + f"?item={self.item2.pk}")
        self.assertEqual(r.context["sel"]["key"], str(self.item2.pk))
        self.assertContains(r, "مقارنة الفروع في نفس البند")

    # ---------- weekly report ----------

    def test_weekly_report_made_kept_and_sent(self):
        from ..digest import due_week, make
        from ..models import DigestSettings, WeeklyDigest
        ds = DigestSettings.get()
        self.assertTrue(ds.enabled)
        self.assertEqual(ds.roles, ["admin", "quality_manager"])
        week = datetime.date(2026, 11, 28)
        self.rate(self.a, week, 0, 2)
        d = make(week, by=self.admin_user)
        self.assertTrue(d.pdf.read(4) == b"%PDF")
        self.assertEqual(d.summary["reports"]["quality"]["n"], 1)
        self.assertTrue(any("التقرير الأسبوعي" in t for t in self.texts(self.qm)))
        self.assertEqual(self.texts(self.insp), [])
        self.client.force_login(self.qm)
        self.assertEqual(self.client.get(reverse("digest_file", args=[d.pk])).status_code, 200)
        self.assertContains(self.client.get(reverse("digests")), "الأرشيف")
        self.client.force_login(self.insp)
        self.assertEqual(self.client.get(reverse("digest_file", args=[d.pk])).status_code, 403)
        # on schedule: Saturday 09:00, for the week that ended
        sat = datetime.date(2026, 12, 5)
        self.assertIsNone(due_week(ds, self.at(sat, 8)))
        self.assertEqual(due_week(ds, self.at(sat, 9, 30)), week)
        self.assertEqual(due_week(ds, self.at(sat + datetime.timedelta(days=3), 1)), week)
        make(week)   # made again: still one per week
        self.assertEqual(WeeklyDigest.objects.count(), 1)

    @override_settings(REMINDERS_ENABLED=True)
    def test_weekly_report_on_schedule_once(self):
        from ..digest import send_soon
        from ..models import WeeklyDigest
        sat = datetime.date(2026, 12, 5)
        self.assertIsNone(send_soon(self.at(sat, 8), background=False))
        self.assertIsNotNone(send_soon(self.at(sat, 10), background=False))
        self.assertIsNone(send_soon(self.at(sat, 11), background=False))
        self.assertEqual(list(WeeklyDigest.objects.values_list("week_start", flat=True)),
                         [datetime.date(2026, 11, 28)])

    def test_weekly_settings_page(self):
        r = self.client.post(reverse("digests"), {"kind": "settings", "weekday": "6", "send_time": "08:15",
                                                  "kinds": ["quality"], "roles": ["viewer"], "include_plan": "on"})
        from ..models import DigestSettings
        ds = DigestSettings.get()
        self.assertRedirects(r, reverse("digests"))
        self.assertEqual((ds.enabled, ds.weekday, ds.send_time, ds.kinds, ds.roles),
                         (False, 6, datetime.time(8, 15), ["quality"], ["viewer"]))
        self.assertTrue(ds.include_plan and not ds.include_due and not ds.include_approval)
        self.client.force_login(self.insp)
        self.assertEqual(self.client.get(reverse("digests")).status_code, 403)


    # ---------- monthly report per branch ----------

    def test_monthly_report_per_branch(self):
        from ..models import Evaluation, MonthlyReport, MonthlySettings
        from ..monthly import build, due_month, make
        nov = datetime.date(2026, 11, 1)
        self.rate(self.a, datetime.date(2026, 10, 20), 2, 0)   # the month before: item 2 was a problem
        self.rate(self.a, datetime.date(2026, 11, 3), 0, 2)
        self.rate(self.a, datetime.date(2026, 11, 17), 0, 1)
        self.rate(self.b, datetime.date(2026, 11, 10), 2, 2)
        data = build(self.a, nov)
        q = data["sections"][0]
        self.assertEqual((q["t"].key, q["n"], q["prev_n"]), ("quality", 2, 1))
        rec = {r["full"]: r for r in q["recurring"]}
        self.assertEqual(set(rec), {"نظافة الأرضية", "حرارة الثلاجة"})
        self.assertEqual((rec["نظافة الأرضية"]["times"], rec["نظافة الأرضية"]["before"]), (2, False))
        self.assertEqual((rec["حرارة الثلاجة"]["times"], rec["حرارة الثلاجة"]["before"]), (1, True))
        Evaluation.objects.update(status="closed")
        self.assertEqual(build(self.a, nov)["capa_count"], 0)
        last = Evaluation.objects.get(branch=self.a, date=datetime.date(2026, 11, 17))
        Evaluation.objects.filter(pk=last.pk).update(status="capa")
        data = build(self.a, nov)
        self.assertEqual(data["capa_count"], 2)
        self.assertEqual(data["capa"][0]["rows"][0]["state"], "لسه متكتبش")

        bm = self.user("bm", "branch_manager", [self.a])
        made = make(nov, by=self.admin_user)
        self.assertEqual(len(made), 2)
        self.assertTrue(all(r.pdf.read(4) == b"%PDF" for r in made))
        self.assertEqual(self.texts(bm), ["🗓 التقرير الشهري لفرع البستان عن نوفمبر 2026 جاهز."])
        self.assertEqual(len([t for t in self.texts(self.qm) if "التقارير الشهرية" in t]), 1)
        self.assertEqual(self.texts(self.insp), [])
        rep_a = MonthlyReport.objects.get(branch=self.a)
        self.assertEqual(rep_a.summary["capa"], 2)
        rep_b = MonthlyReport.objects.get(branch=self.b)
        self.client.force_login(bm)
        self.assertEqual(self.client.get(reverse("monthly_file", args=[rep_a.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("monthly_file", args=[rep_b.pk])).status_code, 403)
        r = self.client.get(reverse("monthly"))
        self.assertContains(r, "البستان")
        self.assertNotContains(r, "النخيل")
        self.assertContains(self.client.get(reverse("entry")), "🗓 التقرير الشهري")
        self.client.force_login(self.qm)
        self.assertContains(self.client.get(reverse("monthly")), "النخيل")
        self.client.force_login(self.insp)
        self.assertEqual(self.client.get(reverse("monthly")).status_code, 403)
        self.assertEqual(self.client.get(reverse("monthly_file", args=[rep_a.pk])).status_code, 403)
        make(nov, branches=[self.a])   # made again: still one per branch and month
        self.assertEqual(MonthlyReport.objects.count(), 2)
        ms = MonthlySettings.get()
        dec1 = datetime.date(2026, 12, 1)
        self.assertIsNone(due_month(ms, self.at(dec1, 8)))
        self.assertEqual(due_month(ms, self.at(dec1, 9, 30)), nov)
        self.assertEqual(due_month(ms, self.at(datetime.date(2026, 12, 20), 1)), nov)

    @override_settings(REMINDERS_ENABLED=True)
    def test_monthly_report_on_schedule_once(self):
        from ..models import MonthlyReport
        from ..monthly import send_soon
        dec1 = datetime.date(2026, 12, 1)
        self.assertIsNone(send_soon(self.at(dec1, 8), background=False))
        self.assertEqual(len(send_soon(self.at(dec1, 10), background=False)), 2)
        self.assertIsNone(send_soon(self.at(dec1, 11), background=False))
        self.assertEqual(set(MonthlyReport.objects.values_list("month", flat=True)), {datetime.date(2026, 11, 1)})

    def test_monthly_settings_page(self):
        from ..models import MonthlySettings
        r = self.client.post(reverse("monthly"), {"kind": "settings", "day": "3", "send_time": "07:30",
                                                  "roles": ["viewer"], "branch_roles": ["branch_manager"]})
        self.assertRedirects(r, reverse("monthly"))
        ms = MonthlySettings.get()
        self.assertEqual((ms.enabled, ms.day, ms.send_time, ms.roles, ms.branch_roles),
                         (False, 3, datetime.time(7, 30), ["viewer"], ["branch_manager"]))
        self.assertContains(self.client.get(reverse("settings")), "التقرير الشهري للفروع")
        r = self.client.post(reverse("monthly"), {"kind": "make", "month": "2026-11", "branch": str(self.a.pk)})
        from ..models import MonthlyReport
        rep = MonthlyReport.objects.get()
        self.assertRedirects(r, reverse("monthly_file", args=[rep.pk]), fetch_redirect_response=False)
