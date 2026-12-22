"""The limits of the colours («الإعدادات › حدود الألوان والتقييم»): each one starts as it was in the code, and changing
it changes the pages — corrective actions in time, a supplier's rejection rate, the «new report» form, backups' age."""
from decimal import Decimal

from django.template.loader import render_to_string
from django.urls import reverse

from .. import general
from ..models import Branch, GeneralSettings, Supplier, SupplierReport
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

URL = "?s=grades,ontime,suppliers"
AS_NOW = {"grade_good": 90, "grade_mid": 75, "target_near": 5, "ontime_good": 80, "ontime_mid": 50,
          "reject_good": 10, "reject_mid": 25}


class RatingLimitTests(LoggedIn):
    def setUp(self):
        self.addCleanup(general.forget)   # the next test starts from the database, not this test's row

    def save(self, **values):
        return self.client.post(reverse("general_settings") + URL, {**AS_NOW, **values})

    def test_the_starting_limits_are_the_old_ones(self):
        self.assertEqual([general.ontime_grade(p) for p in (80, 79, 50, 49, None)], ["good", "mid", "mid", "bad", None])
        self.assertEqual([general.reject_grade(p) for p in (10, 11, 25, 26)], ["good", "mid", "mid", "bad"])

    def test_saving_the_page_changes_the_limits(self):
        self.assertEqual(self.save(ontime_good=95, ontime_mid=70, reject_good=2, reject_mid=5).status_code, 302)
        self.assertEqual([general.ontime_grade(p) for p in (95, 80, 60)], ["good", "mid", "bad"])
        self.assertEqual([general.reject_grade(p) for p in (2, 4, 10)], ["good", "mid", "bad"])

    def test_limits_in_the_wrong_order_are_refused(self):
        r = self.save(ontime_good=50, ontime_mid=60, reject_good=30, reject_mid=20)
        self.assertContains(r, "لازم تكون أقل من الأخضر")
        self.assertContains(r, "لازم تكون أكبر من الأخضر")
        self.assertEqual(GeneralSettings.get().ontime_good, 80)

    def test_the_card_opens_the_three_parts_with_their_colours(self):
        self.assertContains(self.client.get(reverse("settings") + "?g=reports"), reverse("general_settings") + URL)
        self.assertContains(self.client.get(reverse("general_settings") + URL), 'class="set-scale"', count=3)

    def test_the_departments_board_follows_the_limits(self):
        row = {"dept": "التوصيل", "total": 4, "on_time": 3, "late": 1, "pct": 75}
        board = lambda: render_to_string("quality/approval/_dept_board.html", {"board": {"depts": [row]}})  # noqa: E731
        self.assertIn('badge g-mid">75%', board())
        self.save(ontime_good=70)
        self.assertIn('badge g-good">75%', board())

    def test_the_goal_on_the_approvals_page_follows_the_limit(self):
        self.save(ontime_good=85)
        self.assertContains(self.client.get(reverse("approvals")), 'الهدف <bdi class="num">85%</bdi>')

    def test_the_suppliers_list_and_its_api_follow_the_limits(self):
        supplier = Supplier.objects.create(name="مورد")
        SupplierReport.objects.create(date="2026-12-01", supplier=supplier, supplier_name="مورد", product_name="لبن",
                                      total_qty=Decimal(100), rejected_quality=Decimal(8))
        grade = lambda: self.client.get(reverse("suppliers"), {"from": "2026-12-01", "to": "2026-12-31"}  # noqa: E731
                                        ).context["summary"][0]["quality_grade"]
        self.assertEqual(grade(), "good")
        self.save(reject_good=3, reject_mid=5)
        self.assertEqual(grade(), "bad")
        from ..api_more.suppliers import data_supplier_reports
        self.assertIn("up to 3% good", data_supplier_reports(None, user=self.admin_user)["grade_meaning"])

    def test_the_new_report_form_carries_the_grades_and_the_night_hours(self):
        """entry.js and entry-save.js read them from the form (they had their own numbers)."""
        Branch.objects.create(name="البحر")
        s = GeneralSettings.get()
        s.grade_good, s.grade_mid, s.night_from, s.night_to = 88, 66, 22, 5
        s.save()
        page = self.client.get(reverse("entry"))
        self.assertContains(page, 'data-grade-good="88" data-grade-mid="66"')
        self.assertContains(page, "من <bdi>10 م</bdi> لـ <bdi>5 ص</bdi>")

    def test_the_age_of_the_last_backup_follows_the_server_limits(self):
        from ..monitor import level
        self.assertEqual([level("backup", h) for h in (25, 26, 50)], ["good", "mid", "bad"])
        s = GeneralSettings.get()
        s.server_limits = {"backup": [5, 10]}
        s.save()
        self.assertEqual(level("backup", 25), "bad")
