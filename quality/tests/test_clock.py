"""The timed work (quality/clock.py): done by its service, or by the pages when the service isn't there."""
import datetime
from unittest import mock

from django.urls import reverse
from django.utils import timezone

from .. import clock
from ..models import ClockBeat
from ..monitor import services
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class ClockTests(LoggedIn):
    def setUp(self):
        self.look_again()
        self.addCleanup(self.look_again)

    def look_again(self):
        clock._seen.update(at=None, running=False)

    def rounds_from_a_page(self):
        self.look_again()
        with mock.patch.object(clock, "work") as work:
            self.client.get(reverse("help"))
        return work.call_count

    def test_pages_do_the_work_only_when_the_service_is_not_there(self):
        self.assertEqual(self.rounds_from_a_page(), 1)   # it never ran
        clock.beat()
        self.assertEqual(self.rounds_from_a_page(), 0)
        clock.beat(timezone.now() - datetime.timedelta(minutes=10))   # it stopped
        self.assertEqual(self.rounds_from_a_page(), 1)
        self.assertEqual(ClockBeat.objects.count(), 1)

    def test_the_service_keeps_going_after_a_round_that_failed(self):
        class Stop(Exception):
            pass
        with mock.patch.object(clock, "work", side_effect=[RuntimeError("database restarting"), None]) as work, \
                mock.patch.object(clock, "close_old_connections"), \
                mock.patch.object(clock.time, "sleep", side_effect=[None, Stop]), self.assertLogs("quality.clock"), \
                self.assertRaises(Stop):
            clock.run_forever()
        self.assertEqual(work.call_count, 2)
        self.assertTrue(clock.running())

    def test_a_round_does_the_reminders_and_the_deadlines(self):
        with mock.patch("quality.reminders.run_soon") as reminders, mock.patch("quality.workflow.sweep_soon") as sweep:
            clock.work()
        self.assertTrue(reminders.called and sweep.called)

    def test_the_server_page_says_whether_it_works(self):
        def shown():
            return next(s for s in services() if s["name"] == "المهام التلقائية")
        self.assertFalse(shown()["ok"])
        clock.beat()
        self.assertTrue(shown()["ok"])
        self.assertContains(self.client.get(reverse("server")), "شغّالة كل دقيقة")
