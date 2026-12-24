"""The list of reports: the line on top, its links to a branch, and what an empty filter says."""
import datetime

from django.contrib.auth.models import User
from django.urls import reverse

from ..models import Branch, Evaluation, EvaluationLine
from .helpers import LoggedIn, make_item, setUpModule, tearDownModule  # noqa: F401


class ListPageTests(LoggedIn):
    def setUp(self):
        item = make_item("بند")
        self.good, self.weak = Branch.objects.create(name="القوي"), Branch.objects.create(name="الضعيف")
        for branch, rating in ((self.good, 2), (self.weak, 0)):
            e = Evaluation.objects.create(branch=branch, date=datetime.date.today(),
                                          created_by=User.objects.first())
            EvaluationLine.objects.create(evaluation=e, item=item, rating=rating, item_name="بند", max_score=1)

    def test_the_best_and_the_weakest_branch_open_their_reports(self):
        page = self.client.get(reverse("list"))
        self.assertEqual((page.context["best"]["pk"], page.context["worst"]["pk"]), (self.good.pk, self.weak.pk))
        self.assertContains(page, f"branch={self.weak.pk}")

    def test_an_empty_filter_can_be_cleared(self):
        page = self.client.get(reverse("list"), {"from": "2001-01-01", "to": "2001-01-02"})
        self.assertContains(page, "مفيش نتايج بالفلتر ده")
        self.assertContains(page, "مسح الفلتر")
        self.assertNotContains(page, "sum-line")
