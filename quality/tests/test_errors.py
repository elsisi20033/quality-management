"""«الأخطاء» (quality/errors/): a page that breaks is kept with its details and told about once, the same fault is
counted on its row, a fixed one comes back, and the old ones go by the setting."""
import datetime
import logging
from unittest import mock

from django.contrib.auth.models import User
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from .. import errors, general
from ..errors.recorder import safe_path
from ..models import AlertSetting, AppError, GeneralSettings, Notification, Profile
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class ErrorsTests(LoggedIn):
    def setUp(self):
        self.addCleanup(general.forget)
        self.web = Client(raise_request_exception=False)   # shows the 500 page, as in the real app
        self.web.force_login(self.admin_user)

    def break_page(self, text="boom"):
        with mock.patch("quality.views.pages.render", side_effect=RuntimeError(text)):
            return self.web.get(reverse("help") + "?phone=01000000055")

    def test_a_broken_page_is_kept_and_told_about_once(self):
        self.assertEqual(self.break_page().status_code, 500)
        self.break_page("boom again")
        e = AppError.objects.get()
        self.assertEqual((e.times, e.path, e.method, e.user_label), (2, reverse("help"), "GET", "boss"))
        self.assertEqual(e.title, "RuntimeError: boom again")
        self.assertIn("quality/views/pages.py", e.place)
        self.assertIn("Traceback", e.trace)
        self.assertNotIn("01000000055", e.path + e.trace)
        n = Notification.objects.get(user=self.admin_user)
        self.assertEqual(n.url, reverse("errors"))
        self.assertIn("RuntimeError: boom", n.text)

    def test_a_fault_of_background_work_is_kept(self):
        try:
            raise ValueError("late")
        except ValueError:
            logging.getLogger("quality.some_job").exception("the job failed")
        e = AppError.objects.get()
        self.assertEqual((e.title, e.path), ("ValueError: late", ""))

    def test_warnings_and_missing_pages_are_not_faults(self):
        logging.getLogger("quality.push").warning("no answer")
        self.assertEqual(self.web.get("/no-such-page/").status_code, 404)
        self.assertFalse(AppError.objects.exists())

    def test_the_page_and_a_fixed_fault_that_comes_back(self):
        self.break_page()
        e = AppError.objects.get()
        self.assertContains(self.client.get(reverse("errors")), "RuntimeError: boom")
        self.assertRedirects(self.client.post(reverse("error_fixed", args=[e.pk])), reverse("errors"))
        self.assertNotContains(self.client.get(reverse("errors")), "RuntimeError: boom")
        self.assertContains(self.client.get(reverse("errors") + "?show=fixed"), "RuntimeError: boom")
        self.break_page()
        e.refresh_from_db()
        self.assertIsNone(e.fixed_at)
        self.assertEqual(Notification.objects.filter(user=self.admin_user).count(), 2)

    def test_only_with_the_permission(self):
        user = User.objects.create_user("insp", password="x")
        Profile.objects.create(user=user, role="inspector")
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse("errors")).status_code, 403)
        self.break_page()
        e = AppError.objects.get()
        self.assertEqual(self.client.post(reverse("error_fixed", args=[e.pk])).status_code, 403)

    def test_the_alert_can_be_switched_off(self):
        AlertSetting.objects.create(key="errors.new", on=False)
        self.break_page()
        self.assertTrue(AppError.objects.exists())
        self.assertFalse(Notification.objects.exists())

    def test_keeping_a_fault_never_breaks_anything(self):
        with mock.patch("quality.errors.recorder.keep", side_effect=RuntimeError("no database")), \
                mock.patch("config.error_log.KeepErrors.handleError"):
            self.assertEqual(self.break_page().status_code, 500)

    def test_old_faults_go_by_the_setting(self):
        self.break_page()
        AppError.objects.update(last_at=timezone.now() - datetime.timedelta(days=20))
        errors.tidy()
        self.assertTrue(AppError.objects.exists())
        s = GeneralSettings.get()
        s.errors_keep_days = 10
        s.save()
        errors.tidy()
        self.assertFalse(AppError.objects.exists())

    def test_an_invitation_code_is_not_kept(self):
        self.assertEqual(safe_path("/invite/" + "a1B2" * 12 + "/"), "/invite/…/")
        self.assertEqual(safe_path("/evaluations/247/"), "/evaluations/247/")
