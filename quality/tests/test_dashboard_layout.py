"""The order of the parts of «لوحة المتابعة» (dashboard_layout.py), set from «الإعدادات العامة»."""
import re

from django import forms
from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from .. import general
from ..dashboard_layout import blocks, clean_order, default_order
from ..models import Branch, Evaluation, EvaluationLine, GeneralSettings, Profile
from .helpers import LoggedIn, make_item, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


def set_order(keys):
    s = GeneralSettings.get()
    s.dash_order = keys
    s.save()


class DashboardOrderTests(LoggedIn):
    def setUp(self):
        self.addCleanup(general.forget)   # the next test starts from the database, not this test's row

    def page_order(self):
        """The parts as they come on the dashboard page."""
        html = self.client.get(reverse("dashboard")).content.decode()
        return re.findall(r'data-block="(\w+)"', html)

    def add_visit(self):
        branch = Branch.objects.create(name="فرع ١", type="sales", order=1)
        item = make_item("نظافة الأرضيات", 10, "النظافة", 1)
        e = Evaluation.objects.create(branch=branch, date=timezone.localdate())
        EvaluationLine.objects.create(evaluation=e, item=item, item_name=item.name, section=item.section,
                                      max_score=10, rating=1, problem=True)

    def test_saved_order_is_put_in_shape(self):
        self.assertEqual(clean_order(None), default_order())
        order = clean_order(["problems", "nothing", "kpi", "problems"])
        self.assertEqual(order[:2], ["problems", "kpi"])           # unknown and repeated keys are dropped
        self.assertEqual(sorted(order), sorted(default_order()))   # the missing parts come back at the end

    def test_half_parts_pair_up_and_a_lone_one_takes_the_whole_width(self):
        set_order(["trend", "kpi", "branches", "weak", "sections", "problems"])
        data = {"capa": None, "matrix": None, "company": []}   # parts with nothing to show are left out
        got = [(b["key"], b["wide"]) for b in blocks(data)]
        self.assertEqual(got, [("trend", True), ("kpi", True), ("branches", False), ("weak", False),
                               ("sections", True), ("problems", True)])

    def test_changing_the_setting_changes_the_page(self):
        self.add_visit()
        self.assertEqual(self.page_order()[:3], ["kpi", "capa", "trend"])   # the starting order
        set_order(["problems", "sections", "kpi"])
        self.assertEqual(self.page_order()[:3], ["problems", "sections", "kpi"])

    def test_saving_the_order_from_the_settings_page(self):
        from ..general_page import GeneralForm
        f = GeneralForm(instance=GeneralSettings.get())
        data = {n: f[n].value() for n in f.fields if f[n].value() not in (None, False)
                and not isinstance(f.fields[n], forms.FileField)}
        page = self.client.get(reverse("general_settings"))
        self.assertContains(page, "ترتيب لوحة المتابعة")
        self.assertContains(page, 'name="dash_order" value="problems"')
        data["dash_order"] = ["weak", "kpi"]
        self.assertEqual(self.client.post(reverse("general_settings"), data).status_code, 302)
        saved = GeneralSettings.get().dash_order
        self.assertEqual(saved[:2], ["weak", "kpi"])
        self.assertEqual(len(saved), len(default_order()))   # the parts left out are kept, at the end

    def test_shortcut_only_for_who_can_change_the_settings(self):
        self.add_visit()
        link = reverse("general_settings") + "#gen-dashboard"
        self.assertContains(self.client.get(reverse("dashboard")), link)
        qm = User.objects.create_user("qm", password="x")
        Profile.objects.create(user=qm, role="quality_manager")
        self.client.force_login(qm)
        self.assertNotContains(self.client.get(reverse("dashboard")), link)
