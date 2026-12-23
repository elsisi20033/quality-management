"""Opening pages too fast makes the person wait a little; only a program on a timer gets its account stopped."""
import datetime
from importlib import import_module

from django.apps import apps
from django.contrib.auth.models import User
from django.db.models import F
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from ..auto_use import looks_automatic
from ..models import LoginEvent, Notification, PageHit, Profile, SecuritySettings
from .helpers import setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class WaitTests(TestCase):
    def setUp(self):
        self.change(bot_guard=True)
        self.admin = User.objects.create_superuser("boss", "", "x")
        self.user = User.objects.create_user("samy", password="x")
        Profile.objects.create(user=self.user, role="branch_manager")
        self.client.force_login(self.user)

    def tearDown(self):
        self.change(bot_guard=False)

    def change(self, **values):
        s = SecuritySettings.get()
        for name, value in values.items():
            setattr(s, name, value)
        s.save()   # also forgets the kept copy of the settings

    def open(self, times, page="notifications"):
        """Open different addresses of one page quickly; the last answer."""
        for i in range(times):
            answer = self.client.get(reverse(page), {"n": i})
        return answer

    def go_back(self, seconds):
        """As if everything so far happened `seconds` earlier."""
        back = F("at") - datetime.timedelta(seconds=seconds)
        PageHit.objects.update(at=back)
        LoginEvent.objects.update(at=back)

    def test_too_fast_waits_and_the_account_stays_on(self):
        self.assertEqual(self.open(9).status_code, 200)
        answer = self.open(1)
        self.assertContains(answer, "استنى شوية", status_code=429)
        self.assertEqual(answer["Refresh"], "31")
        self.assertEqual(self.open(1).status_code, 429)   # still waiting
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active)
        self.assertEqual(LoginEvent.objects.filter(kind="wait", user=self.user).count(), 1)

    def test_goes_on_after_the_wait(self):
        self.open(10)
        self.go_back(31)
        self.assertEqual(self.open(9).status_code, 200)   # the pages before the wait don't count again

    def test_length_of_the_wait_from_settings(self):
        self.change(slow_wait_seconds=120)
        self.open(10)
        self.go_back(31)
        self.assertEqual(self.open(1).status_code, 429)
        self.go_back(90)
        self.assertEqual(self.open(1).status_code, 200)

    def test_limit_from_settings(self):
        self.change(burst_pages=3)
        self.assertEqual(self.open(3).status_code, 429)

    def test_saving_works_during_the_wait(self):
        self.open(10)
        self.assertNotEqual(self.client.post(reverse("presence")).status_code, 429)

    def test_ten_pages_in_twenty_seconds_is_a_person(self):
        """What stopped a customer service account on 2026-12-22."""
        for i in range(12):
            self.assertEqual(self.open(1).status_code, 200)
            self.go_back(2)

    def test_admins_told_once_a_day(self):
        self.open(10)
        LoginEvent.objects.filter(kind="wait").update(at=timezone.localtime().replace(hour=0, minute=0, second=0,
                                                                                      microsecond=0))
        self.change(slow_wait_seconds=5)
        PageHit.objects.all().delete()
        self.open(10)
        self.assertEqual(Notification.objects.filter(user=self.admin, text__contains="استنى شوية").count(), 1)

    def test_exports_page_reloading_itself_is_not_counted(self):
        self.assertEqual(self.open(20, "exports").status_code, 200)
        self.assertFalse(PageHit.objects.exists())

    def visits_every_hour(self):
        now = timezone.now()
        for i in range(6):
            PageHit.objects.create(user=self.user, path="/evaluations/", at=now - datetime.timedelta(hours=i))

    def test_a_program_on_a_timer_is_still_stopped(self):
        self.visits_every_hour()
        self.assertEqual(self.open(1).status_code, 403)
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)

    def test_turned_on_again_is_not_stopped_for_the_old_visits(self):
        self.visits_every_hour()
        self.assertTrue(looks_automatic(self.user))
        LoginEvent.objects.create(user=self.user, kind="bot")
        self.assertEqual(looks_automatic(self.user), "")


class RaiseLimitsTests(TestCase):
    """The migration raises the old starting limits, and leaves a limit somebody chose."""

    def test_only_untouched_limits_are_raised(self):
        raise_limits = import_module("quality.migrations.0098_auto_use_wait").raise_limits
        SecuritySettings.objects.update(burst_pages=5, burst_seconds=3, burst2_pages=12, burst2_seconds=20,
                                        same_page_count=6, same_page_seconds=60)
        raise_limits(apps, None)
        s = SecuritySettings.objects.get()
        self.assertEqual((s.burst_pages, s.burst_seconds), (10, 5))
        self.assertEqual((s.burst2_pages, s.burst2_seconds), (12, 20))
        self.assertEqual((s.same_page_count, s.same_page_seconds), (15, 60))
