"""The bakery's daily and weekly checklists (migration 0162): they take the place of the production manager's reports in
the bakery only, and the «new report» page lists only the branches a report is done in."""
import datetime
import importlib

from django.apps import apps
from django.urls import reverse

from ..models import (
    Branch,
    Evaluation,
    Item,
    ItemScope,
    ReportType,
    Role,
    forget_report_types,
    items_for_type,
)
from ..permissions import forget_roles
from .helpers import LoggedIn, make_user, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

start = importlib.import_module("quality.migrations.0162_bakery_checklists").start
DAY = datetime.date(2026, 12, 1)


class BakeryChecklistTests(LoggedIn):
    def setUp(self):
        self.addCleanup(forget_report_types)
        self.addCleanup(forget_roles)
        self.kitchen = Branch.objects.create(name="الإنتاج", type="production")
        self.bakery = Branch.objects.create(name="الفرن", type="bakery")
        for key, name, period in (("r7", "يومي مدير الإنتاج", "day"), ("r10", "أسبوعي مدير الإنتاج", "week")):
            ReportType.objects.create(key=key, name=name, mode="checklist", period=period, audience="chain")
            item = Item.objects.create(kind=key, section="عام", name=f"بند {name}")
            for place in ("production", "bakery"):
                ItemScope.objects.create(item=item, location_type=place, max_score=1)
        Role.objects.create(code="maker", name="مدير انتاج", caps=[
            "report.r7.view", "report.r7.edit", "report.r10.view", "report.r10.edit"])
        self.maker = make_user("maker", "maker")
        self.maker.profile.branches.add(self.kitchen, self.bakery)
        self.client.force_login(self.maker)
        self.fill("r7", self.bakery)   # done in the bakery before the change
        self.old = Evaluation.objects.get(kind="r7")
        start(apps, None)
        forget_report_types()
        forget_roles()

    def fill(self, report, branch, day=DAY, missed=None):
        data = {"report": report, "branch": branch.pk, "date": day.isoformat()}
        for item in items_for_type(branch.type, report):
            data[f"item_{item.pk}"] = "1"
            if item.name == missed:
                data.update({f"item_{item.pk}": "0", f"note_{item.pk}": "الميزان عطلان"})
        return self.client.post(reverse("entry"), data)

    def test_the_items_are_the_bakerys_alone(self):
        self.assertEqual(len(items_for_type("bakery", "bakeryday")), 20)
        self.assertEqual(len(items_for_type("bakery", "bakeryweek")), 4)
        self.assertEqual([i.section for i in items_for_type("bakery", "bakeryday")],
                         ["قبل بدء الإنتاج"] * 7 + ["أثناء الإنتاج"] * 7 + ["نهاية اليوم"] * 6)
        self.assertEqual(items_for_type("production", "bakeryday"), [])

    def test_the_old_reports_leave_the_bakery_only(self):
        for key in ("r7", "r10"):
            self.assertEqual(items_for_type("bakery", key), [])
            self.assertEqual(len(items_for_type("production", key)), 1)
        self.assertEqual(self.client.get(reverse("detail", args=[self.old.pk])).status_code, 200)
        self.assertEqual(self.old.lines.count(), 1)

    def test_whoever_filled_in_the_old_ones_fills_in_the_new_ones(self):
        missed = "التأكد من معايرة الميزان وتصفيره وتجهيز ميزان العجين."
        self.fill("bakeryday", self.bakery, missed=missed)
        self.fill("bakeryday", self.bakery, DAY + datetime.timedelta(days=1))
        self.fill("bakeryweek", self.bakery)
        self.fill("bakeryweek", self.bakery, DAY + datetime.timedelta(days=1))   # the same week: the same report
        self.assertEqual(Evaluation.objects.filter(kind="bakeryday").count(), 2)
        self.assertEqual(Evaluation.objects.filter(kind="bakeryweek").count(), 1)
        report = Evaluation.objects.get(kind="bakeryday", date=DAY)
        self.assertEqual(report.lines.get(problem=True).note, "الميزان عطلان")
        self.assertContains(self.client.get(reverse("detail", args=[report.pk])), "تم 19 من 20")

    def test_running_it_again_adds_nothing(self):
        start(apps, None)
        self.assertEqual(Item.objects.filter(kind="bakeryday").count(), 20)
        self.assertEqual(Role.objects.get(code="maker").caps.count("report.bakeryday.edit"), 1)

    def test_a_new_install_starts_empty(self):
        ReportType.objects.filter(key__in=("r7", "r10", "bakeryday", "bakeryweek")).delete()
        start(apps, None)
        self.assertFalse(ReportType.objects.filter(key__startswith="bakery").exists())

    def shown(self, report, **more):
        return self.client.get(reverse("entry"), {"report": report, **more}).context

    def test_a_report_lists_only_the_branches_it_is_done_in(self):
        self.assertEqual(self.shown("bakeryday")["branches"], [self.bakery])
        self.assertEqual(self.shown("r7")["branches"], [self.kitchen])
        # coming from the bakery's tab: choose a branch, not an empty form
        page = self.shown("r7", branch=self.bakery.pk)
        self.assertIsNone(page["branch"])
        self.assertEqual(self.shown("bakeryday", branch=self.bakery.pk)["branch"], self.bakery)

    def test_a_report_without_items_yet_lists_every_branch(self):
        Item.objects.filter(kind="bakeryday").update(active=False)
        self.assertEqual(self.shown("bakeryday")["branches"], [self.kitchen, self.bakery])
