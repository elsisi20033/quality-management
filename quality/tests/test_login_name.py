"""The sign-in name is tidied before the password is checked (quality/login_name.py): capitals and spaces."""
from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse

from ..login_name import tidy
from ..models import LoginEvent, Profile, SecuritySettings
from .helpers import setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class LoginNameTests(TestCase):
    """New staff type «Ahmed.Khaled», «ahmed. khaled» or «Ahmed Khaled»: all sign in to ahmed.khaled."""

    def setUp(self):
        self._setting(True)
        self.user = User.objects.create_user("ahmed.khaled", password="Pw.12345678")
        Profile.objects.create(user=self.user, role="branch_manager", all_branches=True)

    def _setting(self, on):
        from ..security import _cache
        SecuritySettings.objects.update(forgiving_login=on, single_session=False, alert_new_device=False,
                                         bot_guard=False, allowed_countries="", blocked_networks="")
        _cache["s"] = None

    def _login(self, username, password="Pw.12345678"):
        return Client().post(reverse("login"), {"username": username, "password": password},
                             HTTP_X_FORWARDED_FOR="41.33.1.2")

    def test_capitals_and_spaces_sign_in(self):
        for typed in ["Ahmed.khaled", "AHMED.KHALED", " ahmed.khaled ", "ahmed. khaled", "Ahmed .Khaled",
                      "Ahmed Khaled"]:
            with self.subTest(typed=typed):
                self.assertRedirects(self._login(typed), "/", fetch_redirect_response=False)

    def test_turkish_capital_i_is_a_plain_i(self):
        User.objects.create_user("ibrahim.mohamed", password="Pw.12345678")
        self.assertEqual(tidy("İbrahim.mohamed"), "ibrahim.mohamed")

    def test_the_password_must_still_be_right(self):
        r = self._login("Ahmed.Khaled", "wrong")
        self.assertContains(r, "كلمة السر غلط")
        ev = LoginEvent.objects.get(kind="failed")
        # the failed try is put on the account, and the log keeps what was typed
        self.assertEqual((ev.user, ev.username), (self.user, "ahmed.khaled"))
        self.assertIn("Ahmed.Khaled", ev.note)

    def test_a_name_that_matches_no_account_is_left_as_typed(self):
        self.assertEqual(tidy("Mohamed Ali"), "Mohamed Ali")
        self.assertEqual(tidy("محمود فوزي"), "محمود فوزي")
        self.assertEqual(tidy(""), "")

    def test_two_older_accounts_differing_only_in_capitals_are_not_guessed(self):
        User.objects.create_user("Sara.Ali", password="x")
        User.objects.create_user("sara.ali", password="y")
        self.assertEqual(tidy("SARA.ALI"), "SARA.ALI")

    def test_an_older_account_saved_with_capitals_still_signs_in(self):
        User.objects.create_user("Mona.Adel", password="Pw.12345678")
        self.assertRedirects(self._login("mona.adel"), "/", fetch_redirect_response=False)

    def test_the_setting_switches_it_off(self):
        self._setting(False)
        self.assertContains(self._login("Ahmed.Khaled"), "كلمة السر غلط")
        self.assertRedirects(self._login("ahmed.khaled"), "/", fetch_redirect_response=False)

    def test_wrong_passwords_in_different_spellings_count_toward_one_lockout(self):
        for typed in ["Ahmed.khaled", "ahmed. khaled", "AHMED.KHALED", "Ahmed Khaled", "ahmed.khaled"]:
            self._login(typed, "wrong")
        # five wrong tries on the same account: even the right password is refused for now
        self.assertNotIn("_auth_user_id", self._login("ahmed.khaled").wsgi_request.session)
