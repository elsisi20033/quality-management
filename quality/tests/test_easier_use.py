"""«تسهيل الاستخدام»: approving from the list, the mark when a branch reaches its target, the next item of the report's
form and what is behind the dashboard's numbers. («تراجع» is in test_undo.py, the search in test_quick_search.py.)"""
from decimal import Decimal

from django.test import override_settings
from django.urls import reverse

from .. import general
from ..dashboard_details import same_view
from ..models import Branch, GeneralSettings, Target
from .helpers import TMP_MEDIA, ApprovalSetup, setUpModule, tearDownModule  # noqa: F401


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class EasierUseTests(ApprovalSetup):
    def setUp(self):
        super().setUp()
        self.addCleanup(general.forget)

    def turn_off(self, name):
        s = GeneralSettings.get()
        setattr(s, name, False)
        s.save()

    # ── approving from the list
    def test_approve_from_the_list(self):
        self.save_visit(ra=0)
        self.client.force_login(self.qm)
        page = self.client.get(reverse("approvals"))
        self.assertContains(page, "أكّد القبول", 1)   # in «مطلوب منك» only
        self.assertContains(page, "50.0%")
        r = self.client.post(reverse("evaluation_decide", args=[self.visit().pk]), {"action": "approve", "back": "all"})
        self.assertRedirects(r, reverse("approvals") + "?show=all")
        self.assertEqual(self.visit().status, "capa")
        self.assertNotContains(self.client.get(reverse("approvals")), "أكّد القبول")

    def test_no_button_for_who_may_not_approve_or_when_off(self):
        self.save_visit(ra=0)
        self.client.force_login(self.ops)
        self.assertNotContains(self.client.get(reverse("approvals")), "أكّد القبول")
        self.turn_off("easy_approve")
        self.client.force_login(self.qm)
        self.assertNotContains(self.client.get(reverse("approvals")), "أكّد القبول")

    # ── the target
    def saved_page(self, **ratings):
        return self.client.get(self.save_visit(**ratings).url)

    def test_the_mark_shows_once_when_the_target_is_reached(self):
        Target.objects.create(kind="quality", percent=Decimal(90))
        self.assertNotContains(self.saved_page(ra=0), "حقق هدفه")       # 50%
        page = self.saved_page(ra=2)                                    # 100%
        self.assertContains(page, "toast goal")
        self.assertContains(page, "والهدف \u206890%\u2069")
        self.assertNotContains(self.saved_page(ra=2), "حقق هدفه")       # it was there already

    def test_no_mark_without_a_target_or_when_off(self):
        self.assertNotContains(self.saved_page(ra=2), "حقق هدفه")
        self.turn_off("easy_goal")
        Target.objects.create(kind="quality", percent=Decimal(90))
        self.save_visit(ra=0)
        self.assertNotContains(self.saved_page(ra=2), "حقق هدفه")

    # ── the next item
    def test_the_next_items_script_has_a_switch(self):
        self.client.force_login(self.insp)
        url = reverse("entry") + f"?branch={self.branch.pk}"
        self.assertContains(self.client.get(url), "entry-next.js")
        self.turn_off("easy_next")
        self.assertNotContains(self.client.get(url), "entry-next.js")

    # ── the dashboard's numbers
    def test_the_details_show_the_number_that_was_pressed(self):
        self.save_visit(ra=1)
        e = self.visit()
        self.client.force_login(self.qm)
        dash = self.client.get(reverse("dashboard"), {"p": "30"})
        cell = next(c for c in dash.context["matrix"]["rows"][0]["cells"] if c["name"] == "نظافة")
        self.assertContains(dash, reverse("dashboard_details") + "?p=30&amp;")
        r = self.client.get(reverse("dashboard_details"), {"p": "30", "branch": self.branch.pk, "section": "نظافة"})
        self.assertEqual(r.context["pct"], cell["pct"])
        self.assertContains(r, reverse("detail", args=[e.pk]) + f"#line-{e.lines.get(item=self.a).pk}")
        self.assertNotContains(r, "درجة الحرارة")

    def test_the_details_of_one_item(self):
        self.save_visit(ra=1)
        self.client.force_login(self.qm)
        r = self.client.get(reverse("dashboard_details"), {"p": "30", "item": self.a.pk})
        self.assertEqual([it["full"] for it in r.context["lost"]], ["نظافة الثلاجة"])

    def test_the_details_of_a_branch_that_isnt_theirs(self):
        self.save_visit(ra=1)
        self.approve(self.visit())
        far = Branch.objects.create(name="بعيد")
        self.client.force_login(self.user("bm2", "branch_manager", [far]))
        r = self.client.get(reverse("dashboard_details"), {"p": "30", "branch": self.branch.pk})
        self.assertNotContains(r, self.branch.name)
        self.assertIsNone(r.context["pct"])

    def test_the_links_keep_the_dashboards_choices(self):
        data = {"preset": "custom", "start": self.date, "end": self.date, "report": "maintenance", "type": "sales"}
        self.assertEqual(same_view(data), f"p=custom&from={self.date}&to={self.date}&report=maintenance&type=sales&")

    # ── the settings page
    def test_the_switches_are_on_the_settings_page(self):
        self.client.force_login(self.user("boss", "admin"))
        url = reverse("general_settings") + "?s=easier"
        page = self.client.get(url)
        numbers = {"undo_seconds": 9, "search_rows": 4, "live_seconds": 60, "pages_ahead": 2, "note_tips": 3,
                   "note_tips_days": 180}
        for name in ("easy_next", "easy_approve", "easy_undo", "easy_search", "easy_changes", "easy_last_time", "easy_answers",
                     "easy_draw", "easy_live", "easy_goal", *numbers):
            self.assertContains(page, f'name="{name}"')
        self.client.post(url, {**numbers, "easy_undo": "on"})
        s = GeneralSettings.get()
        self.assertEqual((s.undo_seconds, s.easy_undo, s.easy_next), (9, True, False))
