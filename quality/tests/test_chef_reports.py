"""The head chef's daily and weekly checklists (migration 0162): their items, how often, and who fills and sees them."""
import datetime
import importlib

from django.apps import apps
from django.urls import reverse

from ..models import Branch, Department, Evaluation, Item, ReportType, Role, forget_report_types, items_for_type
from ..permissions import forget_roles
from .helpers import LoggedIn, make_user, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

start = importlib.import_module("quality.migrations.0162_chef_reports").start


class ChefReportsTests(LoggedIn):
    def setUp(self):
        self.addCleanup(forget_report_types)
        self.addCleanup(forget_roles)
        self.branch = Branch.objects.create(name="فرع", type="sales")
        department = Department.objects.create(name="تشغيل الشيف")
        self.boss_job = Role.objects.create(code="sector", name="مدير القطاع", caps=[], department=department)
        self.chef_job = Role.objects.create(code="chef", name="الشيف العمومي", caps=[], parent=self.boss_job,
                                            department=department)
        start(apps, None)
        self.chef = make_user("chef", "chef", all_branches=True)

    def fill(self, report, day, missing=0, note=""):
        """Saves the report with its first `missing` items not done; every item gets `note`."""
        data = {"report": report, "branch": self.branch.pk, "date": day.isoformat()}
        for place, item in enumerate(items_for_type("sales", report)):
            data[f"item_{item.pk}"] = "0" if place < missing else "1"
            data[f"note_{item.pk}"] = note
        return self.client.post(reverse("entry"), data)

    def test_the_items_of_each_report(self):
        for key, period, count in (("chef_daily", "day", 22), ("chef_weekly", "week", 8)):
            report = ReportType.objects.get(key=key)
            self.assertEqual((report.period, report.mode, report.audience), (period, "checklist", "chain"))
            for place in ("sales", "production", "bakery"):
                self.assertEqual(len(items_for_type(place, key)), count, place)
            self.assertEqual(len(items_for_type("warehouse", key)), 0)

    def test_running_it_again_adds_nothing(self):
        start(apps, None)
        self.assertEqual(Item.objects.filter(kind__startswith="chef_").count(), 30)
        self.chef_job.refresh_from_db()
        self.assertEqual(len(self.chef_job.caps), len(set(self.chef_job.caps)))

    def test_nothing_is_added_without_the_job(self):
        ReportType.objects.filter(key__startswith="chef_").delete()
        Role.objects.filter(code="chef").delete()
        start(apps, None)
        self.assertFalse(ReportType.objects.filter(key__startswith="chef_").exists())

    def test_the_chef_fills_one_a_day_and_one_a_week(self):
        self.client.force_login(self.chef)
        sunday = datetime.date(2026, 12, 6)
        for day in (sunday, sunday, sunday + datetime.timedelta(days=1)):
            self.fill("chef_daily", day)
            self.fill("chef_weekly", day)
        self.assertEqual(Evaluation.objects.filter(kind="chef_daily").count(), 2)
        self.assertEqual(Evaluation.objects.filter(kind="chef_weekly").count(), 1)

    def test_done_not_done_and_a_note_on_every_item(self):
        self.client.force_login(self.chef)
        self.fill("chef_daily", datetime.date(2026, 12, 6), missing=2, note="ملاحظة الشيف")
        report = Evaluation.objects.get(kind="chef_daily")
        self.assertEqual(report.lines.filter(problem=True).count(), 2)
        self.assertEqual(report.lines.filter(note="ملاحظة الشيف").count(), 22)

    def test_who_sees_it(self):
        self.client.force_login(self.chef)
        self.fill("chef_daily", datetime.date(2026, 12, 6))
        url = reverse("detail", args=[Evaluation.objects.get(kind="chef_daily").pk])
        manager = make_user("manager", "branch_manager")
        manager.profile.branches.add(self.branch)
        boss = make_user("sector", "sector", all_branches=True)
        for user, status in ((self.chef, 200), (boss, 200), (make_user("top", "viewer"), 200), (manager, 404)):
            self.client.force_login(user)
            self.assertEqual(self.client.get(url).status_code, status, user)
