"""«إيه اللي اتغيّر» at the top of a report (quality/previous/): against which report it compares, what counts as fixed,
still there and new, who sees it, and its switch."""
import datetime

from django.urls import reverse

from .. import general
from ..models import Evaluation, EvaluationLine, GeneralSettings
from .helpers import ApprovalSetup, make_item, setUpModule, tearDownModule  # noqa: F401  (run around the tests)


class ChangesTests(ApprovalSetup):
    """Four items rated in two reports of the branch: `before` (a week ago) and `now`."""

    def setUp(self):
        super().setUp()
        self.addCleanup(general.forget)
        self.c, self.d = make_item("غطا الراس", 2, "العمالة", 3), make_item("غطا المروحة", 2, "نظافة", 4)
        self.before = self.report(7, a=0, b=1, c=2, d=2)
        self.now = self.report(0, a=2, b=0, c=1, d=2)

    def report(self, days_ago, night=False, kind="quality", status="closed", who=None, **ratings):
        e = Evaluation.objects.create(branch=self.branch, date=self.date - datetime.timedelta(days=days_ago), kind=kind,
                                      night=night, status=status, created_by=who or self.insp)
        for letter, rating in ratings.items():
            item = getattr(self, letter)
            EvaluationLine.objects.create(evaluation=e, item=item, section=item.section, item_name=item.name,
                                          max_score=2, rating=rating, problem=rating < 2)
        return e

    def page(self, e=None, who=None):
        self.client.force_login(who or self.qm)
        return self.client.get(reverse("detail", args=[(e or self.now).pk]))

    def names(self, page):
        """{"fixed": the names of its items, "still": …, "new": …}"""
        return {g["key"]: [r["line"].item_name for r in g["rows"]] for g in page.context["changes"]["groups"]}

    def test_fixed_still_there_and_new(self):
        page = self.page()
        self.assertEqual(self.names(page), {"fixed": [self.a.name], "still": [self.b.name], "new": [self.c.name]})
        self.assertContains(page, "إيه اللي اتغيّر عن")
        self.assertContains(page, reverse("detail", args=[self.before.pk]))
        self.assertContains(page, f'href="#line-{self.now.lines.get(item=self.b).pk}"')
        self.assertContains(page, 'الدرجة كانت <bdi class="num">62.5%</bdi> وبقت <bdi class="num">62.5%</bdi>', 0)
        self.assertContains(page, 'الدرجة زي ما هي: <bdi class="num">62.5%</bdi>')

    def test_both_scores_show_when_they_differ(self):
        self.now.lines.filter(item=self.b).update(rating=2, problem=False)
        self.assertContains(self.page(), 'الدرجة كانت <bdi class="num">62.5%</bdi> وبقت <bdi class="num">87.5%</bdi>')

    def test_the_first_report_has_none(self):
        self.assertIsNone(self.page(self.before).context["changes"])
        self.assertNotContains(self.page(self.before), "إيه اللي اتغيّر")

    def test_the_switch(self):
        s = GeneralSettings.get()
        s.easy_changes = False
        s.save()
        self.assertNotContains(self.page(), "إيه اللي اتغيّر")

    def test_only_the_same_kind_of_report_and_the_nearest_one(self):
        self.report(1, kind="maintenance", a=0)
        nearest = self.report(2, a=2, b=2, c=2, d=2)
        self.report(3, a=0)
        self.assertEqual(self.page().context["changes"]["before"], nearest)

    def test_the_day_visit_comes_before_the_night_one(self):
        night = self.report(0, night=True, a=2)
        self.assertEqual(self.page(night).context["changes"]["before"], self.now)
        self.assertEqual(self.page().context["changes"]["before"], self.before)

    def test_a_deleted_report_isnt_compared_with(self):
        gone = self.report(2, a=0)
        gone.deleted_at = gone.created_at
        gone.save(update_fields=["deleted_at"])
        self.assertEqual(self.page().context["changes"]["before"], self.before)

    def test_a_report_they_may_not_open_isnt_named(self):
        waiting = self.report(2, status="pending", a=0)
        self.assertEqual(self.page().context["changes"]["before"], waiting)                 # the quality manager
        self.assertEqual(self.page(who=self.bm).context["changes"]["before"], self.before)  # the branch: approved only

    def test_an_item_deleted_and_written_again_is_the_same_item(self):
        self.before.lines.filter(item=self.b).update(item=None)
        self.assertEqual(self.names(self.page())["still"], [self.b.name])

    def test_a_problem_that_wasnt_rated_again_is_said(self):
        self.now.lines.filter(item=self.b).delete()
        page = self.page()
        self.assertEqual(page.context["changes"]["not_rated"], 1)
        self.assertContains(page, "ماتقيّموش المرة دي")

    def test_no_problems_in_either(self):
        for e in (self.before, self.now):
            e.lines.update(rating=2, problem=False)
        self.assertContains(self.page(), "مفيش مشاكل في الاتنين")
