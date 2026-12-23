"""«الخطة المقترحة للأسبوع» on the visit plan (plan_week.py)."""
import datetime

from django.urls import reverse
from django.utils import timezone

from .. import general, plan_week
from ..models import Branch, GeneralSettings, PlannedVisit, week_start
from ..workflow import weekend
from .helpers import ApprovalSetup, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class PlanWeekTests(ApprovalSetup):

    def setUp(self):
        super().setUp()
        self.other = Branch.objects.create(name="النخيل")
        # next week: all of its days are still to come
        self.start = week_start(timezone.localdate()) + datetime.timedelta(days=7)
        self.today = timezone.localdate()

    def setting(self, **values):
        self.addCleanup(general.forget)
        GeneralSettings.objects.filter(pk=GeneralSettings.get().pk).update(**values)
        general.forget()

    def suggest(self, *branches):
        needs = [{"branch": b, "why": ["سبب"], "score": 1, "last": None} for b in branches]
        return plan_week.suggest([self.insp], needs, self.start, self.today)

    def test_only_their_branches_apart_and_not_on_days_off(self):
        rows = self.suggest(self.branch, self.other)   # the inspector has only the first
        self.assertEqual([r["branch"] for r in rows], [self.branch, self.branch])
        self.assertGreater((rows[1]["date"] - rows[0]["date"]).days, 2)
        self.assertFalse({r["date"].weekday() for r in rows} & set(weekend()))

    def test_the_settings_decide_how_many(self):
        self.setting(plan_per_branch=1)
        self.assertEqual(len(self.suggest(self.branch)), 1)
        self.insp.profile.branches.add(self.other)
        rows = self.suggest(self.branch, self.other)
        self.assertEqual(len({r["date"] for r in rows}), 2)   # one visit a day
        self.setting(plan_per_day=2)
        rows = self.suggest(self.branch, self.other)
        self.assertEqual(len({r["date"] for r in rows}), 1)

    def test_what_is_planned_counts_and_a_past_week_has_none(self):
        for day in (0, 1):
            PlannedVisit.objects.create(date=self.start + datetime.timedelta(days=day), branch=self.branch,
                                        assignee=self.insp, kind="quality")
        self.assertEqual(self.suggest(self.branch), [])
        self.start -= datetime.timedelta(days=14)
        self.assertEqual(self.suggest(self.branch), [])

    def post(self, **data):
        return self.client.post(reverse("plan"), {"week": self.start.isoformat(), "kind": "suggested", **data})

    def test_the_planner_changes_a_row_and_adds_the_ticked_ones(self):
        self.client.force_login(self.qm)
        page = self.client.get(reverse("plan"), {"week": self.start.isoformat()})
        self.assertContains(page, "خطة مقترحة للأسبوع")
        self.assertFalse(PlannedVisit.objects.exists())   # only proposed
        row = lambda n, day: {f"branch_{n}": self.branch.pk, f"day_{n}": day, f"who_{n}": self.insp.pk}
        self.post(pick=["1"], **row(0, 0), **row(1, 3))
        p = PlannedVisit.objects.get()
        self.assertEqual((p.date, p.assignee, p.planned_by), (self.start + datetime.timedelta(days=3), self.insp, self.qm))
        self.assertTrue(any("البستان" in t for t in self.notes(self.insp)))

    def test_not_a_branch_of_theirs_and_not_without_the_permission(self):
        data = {"pick": ["0"], "branch_0": self.other.pk, "day_0": 1, "who_0": self.insp.pk}
        self.client.force_login(self.qm)
        self.post(**data)
        self.client.force_login(self.insp)
        self.assertNotContains(self.client.get(reverse("plan"), {"week": self.start.isoformat()}), "خطة مقترحة")
        self.post(**{**data, "branch_0": self.branch.pk})
        self.assertFalse(PlannedVisit.objects.exists())
