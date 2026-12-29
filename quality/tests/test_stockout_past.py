"""«سجّل لاست حصل قبل كده» (quality/stockouts/past.py): a product that was out and is back goes straight to the log."""
import datetime

from django.urls import reverse
from django.utils import timezone

from ..models import Notification, Stockout
from .helpers import setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)
from .test_stockouts import StockoutSetup


class PastTests(StockoutSetup):
    def setUp(self):
        super().setUp()
        self.now = timezone.localtime().replace(second=0, microsecond=0)

    def ago(self, hours):
        return self.now - datetime.timedelta(hours=hours)

    def past(self, start, end, *products, branch=None, who=None):
        self.client.force_login(who or self.bm)
        return self.client.post(reverse("stockout_past"), {
            "branch": (branch or self.branch).pk, "product": [p.pk for p in products or (self.kofta,)],
            "started_at": f"{self.ago(start):%Y-%m-%dT%H:%M}", "ended_at": f"{self.ago(end):%Y-%m-%dT%H:%M}"}, follow=True)

    def test_it_goes_to_the_log_only(self):
        r = self.past(24 * 10, 24 * 10 - 3, self.kofta, self.rice)
        self.assertEqual(Stockout.objects.count(), 2)
        out = Stockout.objects.get(product=self.kofta)
        self.assertEqual((out.started_at, out.ended_at), (self.ago(240), self.ago(237)))
        self.assertEqual((out.reported_by, out.ended_by, out.product_name), (self.bm, self.bm, "كفتة"))
        self.assertEqual(len(r.context["log"]), 2)   # the log opens on its day, older than the days it shows at first
        self.assertFalse(Notification.objects.filter(kind="stockouts").exists())
        self.client.force_login(self.agent)
        self.assertEqual(self.client.get(reverse("stockout_bar")).content.strip(), b"")

    def test_wrong_times_keep_what_was_written(self):
        for start, end, field in ((2, 5, "ended_at"), (2, 2, "ended_at"), (2, -3, "ended_at"), (24 * 31, 5, "started_at")):
            r = self.past(start, end)
            self.assertIn(field, r.context["past"].errors, (start, end))
        self.assertContains(r, f'value="{self.kofta.pk}" checked')
        self.assertContains(r, 'id="past" open')
        self.assertFalse(Stockout.objects.exists())

    def test_the_same_time_is_never_written_twice(self):
        self.past(10, 6)
        for start, end in ((10, 6), (8, 7), (12, 9), (7, 2)):
            self.assertIn("كفتة", str(self.past(start, end, self.kofta, self.rice).context["past"].errors))
        self.past(6, 4)   # it starts when the other one ended
        self.past(10, 6, self.rice)
        self.assertEqual(Stockout.objects.count(), 3)
        Stockout.objects.create(branch=self.branch, product=self.kofta, product_name="كفتة", started_at=self.ago(3))
        self.past(3.5, 1)   # it is still out
        self.assertEqual(Stockout.objects.count(), 4)

    def test_how_old_comes_from_the_settings(self):
        self.setting(past_days=2)
        self.past(24 * 3, 5)
        self.assertFalse(Stockout.objects.exists())
        self.setting(past_days=5)
        self.past(24 * 3, 5)
        self.assertEqual(Stockout.objects.count(), 1)

    def test_who_may(self):
        self.past(5, 3, branch=self.other)   # not this manager's branch
        self.past(5, 3, who=self.agent)      # only looks
        self.setting(enabled=False)
        self.past(5, 3)
        self.assertFalse(Stockout.objects.exists())
        self.assertNotContains(self.client.get(reverse("stockouts")), 'id="past"')
        self.setting(enabled=True)
        self.assertContains(self.client.get(reverse("stockouts")), 'id="past"')
        self.client.force_login(self.agent)
        self.assertNotContains(self.client.get(reverse("stockouts")), 'id="past"')
