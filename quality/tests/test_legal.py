"""Legal affairs: the weekly checklist of the branches' licences (migration 0129), and the two wordings a checklist's
items may have («تم / لم يتم» and «متاح / غير متاح»)."""
import datetime
import importlib

from django.apps import apps
from django.urls import reverse

from ..models import (
    LOCATION_TYPES,
    Branch,
    Department,
    Evaluation,
    Item,
    RatingScale,
    ReportType,
    forget_report_types,
    items_for_type,
)
from ..permissions import forget_roles
from .helpers import LoggedIn, make_user, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

start = importlib.import_module("quality.migrations.0129_legal_affairs").start


class LegalAffairsTests(LoggedIn):
    def setUp(self):
        self.addCleanup(forget_report_types)
        self.addCleanup(forget_roles)
        self.branches = [Branch.objects.create(name=label, type=code) for code, label in LOCATION_TYPES]
        start(apps, None)
        self.officer = make_user("legal", "legal")

    def fill(self, branch, day=datetime.date(2026, 12, 1), missing=()):
        data = {"report": "legal", "branch": branch.pk, "date": day.isoformat()}
        for item in items_for_type(branch.type, "legal"):
            data[f"item_{item.pk}"] = "0" if item.name in missing else "1"
        return self.client.post(reverse("entry"), data)

    def test_a_new_install_starts_empty(self):
        ReportType.objects.filter(key="legal").delete()
        Item.objects.filter(kind="legal").delete()
        Branch.objects.all().delete()
        start(apps, None)
        self.assertFalse(ReportType.objects.filter(key="legal").exists())

    def test_running_it_again_adds_nothing(self):
        start(apps, None)
        self.assertEqual(Item.objects.filter(kind="legal").count(), 9)
        self.assertEqual(Department.objects.filter(name="الشؤون القانونية").count(), 1)

    def test_every_kind_of_branch_has_the_nine_items(self):
        for branch in self.branches:
            wording = [item.rating.label(0) for item in items_for_type(branch.type, "legal")]
            self.assertEqual(wording, ["غير متاح"] * 8 + ["لم يتم"], branch.name)

    def test_the_officer_fills_every_branch_once_a_week(self):
        self.client.force_login(self.officer)
        for branch in self.branches:
            page = self.client.get(reverse("entry"), {"report": "legal", "branch": branch.pk})
            self.assertContains(page, "غير متاح")
            self.fill(branch, missing=["السجل التجاري", "التشيك على طفايات الحريق"])
        self.assertEqual(Evaluation.objects.filter(kind="legal").count(), len(self.branches))
        report = Evaluation.objects.filter(kind="legal").first()
        self.assertEqual(list(report.lines.filter(problem=True).order_by("id").values_list("label", flat=True)),
                         ["غير متاح", "لم يتم"])
        page = self.client.get(reverse("detail", args=[report.pk]))
        for text in ("تم 7 من 9", "غير متاح", "لم يتم"):
            self.assertContains(page, text)
        self.fill(self.branches[0], datetime.date(2026, 12, 3))   # the same week: the same report
        self.assertEqual(Evaluation.objects.filter(kind="legal").count(), len(self.branches))
        self.fill(self.branches[0], datetime.date(2026, 12, 5))   # Saturday: a new week
        self.assertEqual(Evaluation.objects.filter(kind="legal").count(), len(self.branches) + 1)

    def test_who_sees_it(self):
        self.fill(self.branches[0])
        url = reverse("detail", args=[Evaluation.objects.get(kind="legal").pk])
        manager = make_user("manager", "branch_manager")
        manager.profile.branches.add(self.branches[0])
        for user, status in ((self.officer, 200), (make_user("top", "viewer"), 200), (manager, 404)):
            self.client.force_login(user)
            self.assertEqual(self.client.get(url).status_code, status, user)
        self.client.force_login(self.officer)
        self.assertEqual(self.client.get(reverse("complaints")).status_code, 403)
        for name in ("list", "dashboard", "analysis"):
            self.assertEqual(self.client.get(reverse(name), {"report": "legal"}).status_code, 200, name)


class ChecklistWordingTests(LoggedIn):
    """The wording of a checklist's item is picked in «الفروع والبنود»."""

    def setUp(self):
        self.addCleanup(forget_report_types)
        Branch.objects.create(name="البستان", type="sales")
        self.report = ReportType.objects.create(key="r90", name="ورق", mode="checklist", period="week")
        self.valid = self.save_scale("ساري / منتهي", [(1, "ساري", False), (0, "منتهي", True)])

    def save_scale(self, name, options, **more):
        data = {"kind": "scale_save", "report": "r90", "name": name, **more}
        for n, (value, label, problem) in enumerate(options):
            data.update({f"value_{n}": value, f"label_{n}": label, **({f"problem_{n}": "on"} if problem else {})})
        self.client.post(reverse("setup"), data)
        return RatingScale.objects.filter(name=name).first()

    def rating(self):
        return items_for_type("sales", "r90")[0].rating

    def test_picked_when_adding_and_changed_later(self):
        self.client.post(reverse("setup"), {"kind": "item_add", "report": "r90", "name": "الرخصة",
                                            "score_sales": "1", "scale": self.valid.pk})
        self.assertEqual(self.rating().label(0), "منتهي")
        self.assertContains(self.client.get(reverse("setup"), {"report": "r90"}), "ساري / منتهي")
        item = Item.objects.get(kind="r90")
        self.client.post(reverse("setup"), {"kind": "matrix", "report": "r90", "ids": [item.pk],
                                            f"s_{item.pk}_sales": "1", f"scale_{item.pk}": ""})
        self.assertEqual(self.rating().label(0), "لم يتم")

    def test_only_two_options(self):
        three = [(2, "كامل", False), (1, "ناقص", True), (0, "مفيش", True)]
        self.assertIsNone(self.save_scale("تلاتة", three))
        Item.objects.create(kind="r90", name="الرخصة", scale=self.valid)
        self.save_scale(self.valid.name, three, id=self.valid.pk, report="quality")   # in use by a checklist: stays two
        self.valid.refresh_from_db()
        self.assertTrue(self.valid.two_way)
