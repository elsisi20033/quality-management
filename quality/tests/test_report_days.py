"""«اتعمل ولا لأ» on the dashboard (report_days.py), and the reports seen by person showing on the dashboard."""
import datetime
from unittest import mock

from django.urls import reverse
from django.utils import timezone

from .. import general
from ..models import Branch, Evaluation, EvaluationLine, ReportType
from ..permissions import dashboard_scope
from .helpers import LoggedIn, make_item, make_user, set_general, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

TODAY = datetime.date(2026, 12, 30)   # a Wednesday: its week started on Saturday 26/12


class ReportDaysTests(LoggedIn):
    def setUp(self):
        self.addCleanup(general.forget)
        self.a = Branch.objects.create(name="فرع أ", type="sales", order=1)
        self.b = Branch.objects.create(name="فرع ب", type="sales", order=2)
        self.store = Branch.objects.create(name="المخزن", type="warehouse", order=3)   # the reports have no items for it
        self.daily = self.add_type("d1", "يومي", "day")
        self.weekly = self.add_type("w1", "أسبوعي", "week")

    def add_type(self, key, name, period):
        t = ReportType.objects.create(key=key, name=name, mode="checklist", period=period, audience="chain", order=20)
        t.item = make_item(f"بند {name}", 1, "", 1)
        type(t.item).objects.filter(pk=t.item.pk).update(kind=key)
        return t

    def fill(self, t, branch, day, by=None):
        e = Evaluation.objects.create(branch=branch, date=day, kind=t.key, created_by=by or self.admin_user)
        EvaluationLine.objects.create(evaluation=e, item=t.item, item_name=t.item.name, section="", max_score=1,
                                      rating=1, out_of=1)
        return e

    def open(self, t, **params):
        with mock.patch.object(timezone, "localdate", return_value=TODAY):
            return self.client.get(reverse("dashboard"), {"report": t.key, "p": "month", **params})

    def rows(self, page):
        return {r["branch"]: r for r in page.context["days"]["rows"]}

    def states(self, row):
        return [(c["day"].day, c["state"]) for c in row["cells"]]

    def test_every_report_has_its_tab(self):
        page = self.client.get(reverse("dashboard"))
        for t in (self.daily, self.weekly):
            self.assertContains(page, f"?report={t.key}")

    def test_daily_days_done_and_missed(self):
        self.fill(self.daily, self.a, datetime.date(2026, 12, 27))   # the first ever: nothing is missed before it
        e = self.fill(self.daily, self.a, datetime.date(2026, 12, 29))
        self.fill(self.daily, self.b, TODAY)
        page = self.open(self.daily)
        rows = self.rows(page)
        self.assertEqual(set(rows), {self.a, self.b})
        self.assertEqual(self.states(rows[self.a]), [(27, "done"), (28, "missed"), (29, "done"), (30, "waiting")])
        self.assertEqual((rows[self.a]["done"], rows[self.a]["total"]), (2, 3))   # today isn't over yet
        self.assertEqual((rows[self.b]["done"], rows[self.b]["missed"]), (1, 3))
        self.assertEqual((page.context["days"]["now_done"], page.context["days"]["expected"]), (1, 2))
        self.assertContains(page, f'href="{reverse("detail", args=[e.pk])}" class="rd-cell rd-done"')

    def test_only_the_reports_own_days_are_expected(self):
        ReportType.objects.filter(pk=self.daily.pk).update(due_days=[6, 1])   # Sunday and Tuesday
        self.fill(self.daily, self.a, datetime.date(2026, 12, 27))
        self.assertEqual(self.states(self.rows(self.open(self.daily))[self.a]), [(27, "done"), (29, "missed")])

    def test_weekly_says_whether_this_week_was_done(self):
        self.fill(self.weekly, self.a, datetime.date(2026, 12, 21))   # the week of 19/12
        self.fill(self.weekly, self.a, datetime.date(2026, 12, 28))   # this week
        page = self.open(self.weekly)
        rows = self.rows(page)
        self.assertEqual(self.states(rows[self.a]), [(19, "done"), (26, "done")])
        self.assertEqual(self.states(rows[self.b]), [(19, "missed"), (26, "waiting")])
        self.assertContains(page, "لسه ماتعملش الأسبوع ده", count=1)

    def test_shows_even_when_nothing_was_done(self):
        page = self.open(self.daily)
        self.assertEqual(self.states(self.rows(page)[self.a]), [(30, "waiting")])
        self.assertContains(page, 'id="report-days"')

    def test_the_switch_in_the_reports_settings(self):
        self.assertIsNone(self.client.get(reverse("dashboard")).context["days"])   # quality starts without it
        data = {"kind": "rtype_save", "id": self.daily.pk, "name": "يومي", "mode": "checklist", "period": "day",
                "audience": "chain", "active": "on"}
        self.client.post(reverse("setup"), data)   # an older page doesn't send the switch: kept
        self.assertIsNotNone(self.open(self.daily).context["days"])
        self.client.post(reverse("setup"), {**data, "follow_sent": "1"})
        self.assertIsNone(self.open(self.daily).context["days"])

    def test_how_many_days_are_drawn_is_a_setting(self):
        self.fill(self.daily, self.a, datetime.date(2026, 12, 1))
        set_general(dash_days=10)
        row = self.rows(self.open(self.daily))[self.a]
        self.assertEqual((len(row["cells"]), row["missed"]), (10, 28))   # the count is still of the whole period

    def test_a_report_by_someone_else_counts_as_done_but_stays_closed(self):
        """Someone who sees only their own reports: the day is done, with no link, and its percentage isn't counted."""
        mine, other = (make_user(n, "branch_manager", all_branches=True, caps=["dashboard.view", "report.d1.view"])
                       for n in ("mine", "other"))
        self.fill(self.daily, self.a, datetime.date(2026, 12, 28), by=mine)
        e = self.fill(self.daily, self.a, datetime.date(2026, 12, 29), by=other)
        self.assertEqual(dashboard_scope(mine, "d1"), {mine.pk})
        self.client.force_login(mine)
        page = self.open(self.daily)
        self.assertEqual(self.rows(page)[self.a]["done"], 2)
        self.assertEqual(page.context["kpi"]["visits"], 1)
        self.assertNotContains(page, reverse("detail", args=[e.pk]))
        details = self.client.get(reverse("dashboard_details"), {"report": "d1", "p": "custom", "from": "2026-12-01",
                                                                 "to": "2026-12-30"})
        self.assertEqual(details.context["visits"], 1)

    def test_a_stopped_report_has_no_card(self):
        ReportType.objects.filter(pk=self.daily.pk).update(active=False)
        self.assertIsNone(self.open(self.daily).context["days"])

    def test_the_card_takes_its_place_in_an_order_saved_before_it(self):
        import importlib

        from django.apps import apps

        from ..models import GeneralSettings
        set_general(dash_order=["trend", "kpi", "weak"])
        importlib.import_module("quality.migrations.0162_report_follow_card").after_the_numbers(apps, None)
        self.assertEqual(GeneralSettings.get().dash_order, ["trend", "kpi", "days", "weak"])
