"""«بنود محوّلة للإدارات» (quality/owned/moved.py): a problem that a claim moved to a department takes nothing from the
branch, gives the department no percentage, and is listed as something to do."""
from django.urls import reverse

from .. import claims, owned
from ..models import ClaimSettings, Evaluation
from .helpers import setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)
from .test_claims import ClaimSetup


class MovedItemsTests(ClaimSetup):
    """Item a has a claim about it and is rated 0 in the visit, b has full marks."""

    def setUp(self):
        super().setUp()
        self.claim = self.make_claim()
        self.save_visit(**{f"claim_{self.a.pk}": str(self.claim.pk)})
        Evaluation.objects.update(status="closed")   # approved: on everyone's dashboard
        self.client.force_login(self.qm)

    def page(self, name, *args):
        day = self.visit().date.isoformat()
        return self.client.get(reverse(name, args=args) + f"?p=custom&from={day}&to={day}")

    def test_the_dashboard_lists_it_without_a_percentage(self):
        page = self.page("dashboard")
        self.assertEqual(page.context["kpi"]["avg"], 100)   # nothing taken from the branch
        self.assertEqual(page.context["owned"], [])
        self.assertNotContains(page, "owned-kpi")
        group = page.context["moved"][0]
        self.assertEqual((group["dept"], group["open"], group["done"]), (self.dept, 1, 0))
        self.assertContains(page, 'data-block="moved"')
        self.assertContains(page, reverse("claim_detail", args=[self.claim.pk]))

    def test_a_solved_claim_is_done(self):
        claims.work(self.claim, self.maint, "fixed")
        claims.confirm(self.claim, self.bm)
        group = self.page("dashboard").context["moved"][0]
        self.assertEqual((group["open"], group["done"], group["rows"][0]["open"]), (0, 1, False))

    def test_the_report_and_the_departments_board_list_it_too(self):
        report = self.client.get(reverse("detail", args=[self.visit().pk]))
        self.assertContains(report, "بنود محوّلة للإدارات")
        self.assertNotContains(report, "مستوى الصيانة")
        board = self.page("department_board", self.dept.pk)
        self.assertEqual((board.context["owned"], len(board.context["moved"])), (None, 1))
        self.assertContains(board, "بنود محوّلة للإدارة من البلاغات")

    def test_one_claim_found_in_two_visits_is_one_row(self):
        line = self.visit().lines.get(item=self.a)
        again = self.visit().lines.get(item=self.a)
        again.evaluation_id += 1   # the same item in another visit
        rows = owned.moved_items([line, again], self.qm)[0]["rows"]
        self.assertEqual([r["visits"] for r in rows], [2])

    def test_an_unapproved_report_stays_hidden(self):
        Evaluation.objects.update(status="pending")
        e = self.visit()
        ask = ([e.branch_id], e.date, e.date, ["quality"])
        self.assertEqual(owned.moved_lines(*ask, hide=True).count(), 0)
        self.assertEqual(owned.moved_lines(*ask, hide=["maintenance"]).count(), 1)

    def test_the_setting_puts_them_back_in_the_percentage(self):
        ClaimSettings.objects.update(moved_in_level=True)
        page = self.page("dashboard")
        self.assertEqual([(o["dept"], o["avg"]) for o in page.context["owned"]], [(self.dept, 0)])
        self.assertEqual(self.visit().owned_totals()[0]["pct"], 0)
        self.assertEqual(page.context["kpi"]["avg"], 100)   # still not the branch's
