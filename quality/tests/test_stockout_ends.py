"""«خلصان لحد إمتى» (quality/stockouts/ending.py): until it is back, until the branch closes, or for a length of time."""
import datetime

from django.urls import reverse
from django.utils import timezone

from .. import reminders
from ..models import MenuProduct, Notification, Stockout, StockoutSettings
from ..stockouts import clock, end_due
from ..stockouts.ending import closing_after
from .helpers import setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)
from .test_stockouts import StockoutSetup


def at(day, hour, minute=0):
    return timezone.make_aware(datetime.datetime(2026, 5, day, hour, minute))


class EndingTests(StockoutSetup):
    def ask(self, ends, minutes="", product=None):
        self.client.force_login(self.bm)
        return self.client.post(reverse("stockout_report"), {
            "branch": self.branch.pk, "product": [(product or self.kofta).pk], "ends": ends, "minutes": minutes}, follow=True)

    def close_at(self, time):
        self.branch.closes_at = time
        self.branch.save()

    def test_for_a_length_of_time_then_back_by_itself(self):
        self.ask("span", "60")
        out = Stockout.objects.get()
        self.assertAlmostEqual((out.until - timezone.now()).total_seconds(), 3600, delta=30)
        self.assertContains(self.client.get(reverse("stockouts")), clock(out.until))
        end_due()
        out.refresh_from_db()
        self.assertIsNone(out.ended_at)   # not yet
        Notification.objects.all().delete()
        past = timezone.now() - datetime.timedelta(minutes=5)
        Stockout.objects.update(started_at=past - datetime.timedelta(hours=1), until=past)
        self.assertEqual(self.bar().content.strip(), b"")   # gone at once, before the clock's round
        reminders._last["at"] = -100
        with self.settings(REMINDERS_ENABLED=True):
            reminders.run_soon()
        out.refresh_from_db()
        self.assertEqual((out.ended_at, out.ended_by, out.seconds(), out.by_itself), (past, None, 3600, True))
        told = Notification.objects.filter(kind="stockouts")
        self.assertLessEqual({self.agent.pk, self.bm.pk}, set(told.values_list("user", flat=True)))
        count = told.count()
        end_due()   # once only
        self.assertEqual(told.count(), count)
        self.ask("open")   # still out: it is reported again
        self.assertEqual(Stockout.objects.filter(ended_at=None, until=None).count(), 1)

    def test_available_before_its_time(self):
        self.ask("span", "60")
        self.back(Stockout.objects.get())
        out = Stockout.objects.get()
        self.assertEqual((out.ended_by, out.by_itself), (self.bm, False))

    def test_only_the_lengths_in_the_settings(self):
        for minutes in ("", "x", "45"):
            self.ask("span", minutes)
        self.assertFalse(Stockout.objects.exists())
        self.setting(spans="45")
        self.ask("span", "45")
        self.assertTrue(Stockout.objects.exists())
        self.setting(spans="")
        self.assertNotContains(self.client.get(reverse("stockouts")), 'value="span"')

    def test_until_the_branch_closes(self):
        self.ask("day")   # works 24 hours: it has no end of the day
        self.assertFalse(Stockout.objects.exists())
        self.close_at(datetime.time(2, 0))
        self.ask("day")
        until = timezone.localtime(Stockout.objects.get().until)
        self.assertEqual((until.hour, until.minute), (2, 0))
        self.assertGreater(until, timezone.now())

    def test_the_next_closing_time(self):
        self.assertIsNone(closing_after(self.branch, at(3, 20)))
        self.branch.closes_at = datetime.time(2, 0)   # after midnight
        self.assertEqual(closing_after(self.branch, at(3, 20)), at(4, 2))
        self.assertEqual(closing_after(self.branch, at(4, 1)), at(4, 2))
        self.assertEqual(closing_after(self.branch, at(4, 2)), at(5, 2))
        self.branch.closes_at = datetime.time(23, 30)
        self.assertEqual(closing_after(self.branch, at(3, 20)), at(3, 23, 30))

    def test_reporting_it_again_changes_how_long(self):
        self.ask("open")
        started = Stockout.objects.get().started_at
        self.assertContains(self.ask("span", "120"), "متسجل قبل كده")
        out = Stockout.objects.get()
        self.assertEqual(out.started_at, started)
        self.assertIsNotNone(out.until)
        self.ask("open")
        self.assertIsNone(Stockout.objects.get().until)

    def test_the_settings_page(self):
        self.client.force_login(self.qm)
        url, name = reverse("stockout_settings"), f"closes_{self.branch.pk}"
        self.assertContains(self.client.get(url), name)
        self.client.post(url, {"action": "closing", name: "01:30"})
        self.branch.refresh_from_db()
        self.assertEqual(self.branch.closes_at, datetime.time(1, 30))
        self.client.force_login(self.bm)
        self.assertContains(self.client.get(reverse("stockouts")), 'data-closes="1:30\u00a0AM"')
        self.client.force_login(self.qm)
        self.client.post(url, {"action": "closing", name: ""})   # 24 hours again
        self.branch.refresh_from_db()
        self.assertIsNone(self.branch.closes_at)
        values = {"enabled": "on", "bar_title": "خلص", "refresh_seconds": 30, "bar_products": 1, "back_hours": 1, "past_days": 30, "page_days": 3}
        self.client.post(url, {**values, "spans": "90، 15"})
        self.assertEqual(StockoutSettings.get().span_minutes, [15, 90])
        for wrong in ("ساعة", "0", "99999"):
            self.assertContains(self.client.post(url, {**values, "spans": wrong}), "اكتب أرقام بينها فاصلة")
        self.assertEqual(StockoutSettings.get().span_minutes, [15, 90])
        self.assertTrue(MenuProduct.objects.exists())
