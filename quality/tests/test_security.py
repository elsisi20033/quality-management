"""Protection: bots, devices, countries and the session."""
import datetime

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from ..models import (
    Profile,
)
from .helpers import setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class SecurityTests(TestCase):
    """Blocked networks, one device per account, new-device alert and the automatic-use check."""

    def setUp(self):
        from ..models import SecuritySettings
        from ..security import _cache
        SecuritySettings.objects.update(blocked_networks="9.233.0.0/16", single_session=True,
                                         alert_new_device=True, bot_guard=True)
        _cache["s"] = None
        self.admin = User.objects.create_superuser("boss", "", "x")
        self.bm = User.objects.create_user("bm", password="Pw.12345678")
        Profile.objects.create(user=self.bm, role="branch_manager")
        self.chrome = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"
        self.android = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/131.0 Mobile Safari/537.36"

    def tearDown(self):
        from ..models import SecuritySettings
        from ..security import _cache
        SecuritySettings.objects.update(single_session=False, alert_new_device=False, bot_guard=False,
                                         blocked_networks="")
        _cache["s"] = None

    def _login(self, client, ip, agent):
        return client.post(reverse("login"), {"username": "bm", "password": "Pw.12345678"},
                           HTTP_X_FORWARDED_FOR=ip, HTTP_USER_AGENT=agent)

    def test_login_log_shows_the_country(self):
        from unittest import mock

        from .. import geo

        class FakeReader:
            def get(self, ip):
                return {"country": {"iso_code": "EG"}} if ip.startswith("196.") else None

        geo._lookup.cache_clear()
        self.addCleanup(geo._lookup.cache_clear)
        with mock.patch.object(geo, "_reader", return_value=FakeReader()), \
                mock.patch.dict(geo._state, {"reader": FakeReader()}):
            self.assertEqual(geo.country("196.134.135.86"), {"code": "EG", "name": "مصر", "flag": "🇪🇬"})
            self.assertIsNone(geo.country("8.8.8.8"))
            self.assertEqual(geo.country("192.168.1.5")["name"], "شبكة داخلية")
            self.assertIsNone(geo.country("not an ip"))
            self._login(self.client, "196.134.135.86", self.chrome)
            self.client.logout()
            self.client.force_login(self.admin)
            r = self.client.get(reverse("security"), HTTP_X_FORWARDED_FOR="10.0.0.1")
        self.assertContains(r, "🇪🇬 مصر")
        self.assertEqual(geo.country_name("SA"), "السعودية")   # without the Arabic diacritics

    def test_no_country_database_no_country(self):
        from unittest import mock

        from .. import geo
        with mock.patch.object(geo, "db_path", return_value=geo.Path("/nonexistent/x.mmdb")):
            self.assertIsNone(geo.country("196.134.135.86"))

    def test_blocked_network_refused_before_login(self):
        from ..models import LoginEvent
        r = self.client.get(reverse("login"), HTTP_X_FORWARDED_FOR="9.233.221.140")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.client.get(reverse("login"), HTTP_X_FORWARDED_FOR="196.134.135.86").status_code, 200)
        self.assertTrue(LoginEvent.objects.filter(kind="blocked", ip="9.233.221.140").exists())

    def test_second_device_signs_out_the_first(self):
        from django.test import Client

        from ..models import LoginEvent
        phone, pc = Client(), Client()
        self._login(phone, "196.134.135.86", self.android)
        self.assertEqual(phone.get(reverse("notifications"), HTTP_X_FORWARDED_FOR="196.134.135.86").status_code, 200)
        self._login(pc, "41.33.1.2", self.chrome)
        r = phone.get(reverse("notifications"), HTTP_X_FORWARDED_FOR="196.134.135.86")
        self.assertEqual(r.status_code, 302)
        self.assertTrue(LoginEvent.objects.filter(kind="kicked", user=self.bm).exists())
        self.assertEqual(pc.get(reverse("notifications"), HTTP_X_FORWARDED_FOR="41.33.1.2").status_code, 200)

    def test_new_device_alerts_admins(self):
        from django.test import Client

        from ..models import Notification
        self._login(Client(), "196.134.135.86", self.android)
        self.assertFalse(Notification.objects.filter(user=self.admin).exists())   # first login ever: no alert
        self._login(Client(), "196.134.10.10", self.android)                       # same phone, same network
        self.assertFalse(Notification.objects.filter(user=self.admin).exists())
        self._login(Client(), "41.33.1.2", self.chrome)                            # new PC, new network
        n = Notification.objects.get(user=self.admin)
        self.assertIn("جهاز أو شبكة جديدة", n.text)
        self.assertIn("41.33.1.2", n.text)

    def test_burst_of_pages_stops_the_account(self):
        from ..models import LoginEvent, Notification
        self._login(self.client, "41.33.1.2", self.chrome)
        codes = [self.client.get(reverse("notifications"), HTTP_X_FORWARDED_FOR="41.33.1.2").status_code
                 for _ in range(6)]
        self.assertIn(403, codes)
        self.bm.refresh_from_db()
        self.assertFalse(self.bm.is_active)
        self.assertTrue(LoginEvent.objects.filter(kind="bot", user=self.bm).exists())
        self.assertTrue(Notification.objects.filter(user=self.admin, text__contains="اتوقف حساب").exists())

    def test_pages_opened_by_another_site_dont_stop_the_account(self):
        """Another site can't get someone's account stopped by sending their browser to app pages."""
        self._login(self.client, "41.33.1.2", self.chrome)
        codes = [self.client.get(reverse("notifications"), {"n": i}, HTTP_X_FORWARDED_FOR="41.33.1.2",
                                 HTTP_SEC_FETCH_SITE="cross-site", HTTP_SEC_FETCH_MODE="navigate",
                                 HTTP_SEC_FETCH_DEST="document", HTTP_REFERER="https://attacker.example/x").status_code
                 for i in range(6)]
        self.assertEqual(codes, [200] * 6)
        self.bm.refresh_from_db()
        self.assertTrue(self.bm.is_active)

    def test_hourly_polling_is_caught_and_a_person_is_not(self):
        from ..models import PageHit
        from ..security import looks_automatic
        now = timezone.now()
        for i in range(6):   # every 60 minutes (+/- 40 s), like the tool found on 2026-12-08
            at = now - datetime.timedelta(minutes=60 * (5 - i), seconds=(i % 3) * 20)
            PageHit.objects.create(user=self.bm, at=at, path="/evaluations/")
            PageHit.objects.create(user=self.bm, at=at + datetime.timedelta(seconds=2), path="/evaluations/5/")
        self.assertIn("كل 60 دقيقة", looks_automatic(self.bm, now))
        PageHit.objects.all().delete()
        for minutes in (0, 37, 95, 160, 171, 260, 300):   # a person: uneven gaps, a few pages each time
            at = now - datetime.timedelta(minutes=300 - minutes)
            for k in range(3):
                PageHit.objects.create(user=self.bm, at=at + datetime.timedelta(seconds=20 * k), path=f"/p{k}/")
        self.assertEqual(looks_automatic(self.bm, now), "")

    def test_switching_branch_or_date_on_the_form_is_not_the_same_page(self):
        """An inspector going through branches/dates reloads /evaluate/ with a new query each time."""
        from django.db.models import F

        from ..models import PageHit
        from ..security import looks_automatic
        self._login(self.client, "41.33.1.2", self.chrome)
        for i in range(8):
            self.assertEqual(self.client.get(reverse("entry"), {"branch": i, "date": "2026-12-09"},
                                             HTTP_X_FORWARDED_FOR="41.33.1.2").status_code, 200)
            PageHit.objects.update(at=F("at") - datetime.timedelta(seconds=5))   # a person's pace, no burst
        self.bm.refresh_from_db()
        self.assertTrue(self.bm.is_active)
        for k in range(6):   # the very same address 6 times in a minute is still caught
            PageHit.objects.create(user=self.bm, path="/evaluate/?branch=1&date=2026-12-09",
                                   at=timezone.now() - datetime.timedelta(seconds=8 * k))
        self.assertIn("نفس الصفحة", looks_automatic(self.bm))

    def test_pages_through_the_service_worker_are_counted(self):
        """Chrome sends pages the service worker passes on as Sec-Fetch-Dest: empty + Mode: navigate."""
        self._login(self.client, "41.33.1.2", self.chrome)
        codes = [self.client.get(reverse("notifications"), HTTP_X_FORWARDED_FOR="41.33.1.2", HTTP_SEC_FETCH_SITE="same-origin",
                                 HTTP_SEC_FETCH_MODE="navigate", HTTP_SEC_FETCH_DEST="empty").status_code
                 for _ in range(6)]
        self.assertIn(403, codes)
        self.bm.refresh_from_db()
        self.assertFalse(self.bm.is_active)

    def test_fetch_calls_and_admins_are_not_counted(self):
        from ..models import PageHit
        self._login(self.client, "41.33.1.2", self.chrome)
        for _ in range(8):
            self.client.get(reverse("notifications"), HTTP_SEC_FETCH_DEST="empty", HTTP_SEC_FETCH_MODE="cors")
        self.assertFalse(PageHit.objects.exists())
        self.client.force_login(self.admin)
        for _ in range(8):
            self.assertEqual(self.client.get(reverse("notifications")).status_code, 200)
        self.assertTrue(User.objects.get(pk=self.admin.pk).is_active)

    def test_settings_page_admin_only_and_validates(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("security")).status_code, 200)
        r = self.client.post(reverse("security"), {"blocked_networks": "not-an-ip", "bot_guard": "on"})
        self.assertContains(r, "مش عنوان أو شبكة صح")
        self.client.logout()
        self.client.force_login(self.bm)
        self.assertEqual(self.client.get(reverse("security")).status_code, 403)

    def test_scanner_blocked_after_many_not_found(self):
        from django.core.cache import cache

        from ..models import BlockedIP
        cache.clear()
        ip = "34.156.189.95"
        for i in range(20):
            self.assertEqual(self.client.get(f"/nothing-{i}/", HTTP_X_FORWARDED_FOR=ip).status_code, 404)
        self.assertTrue(BlockedIP.objects.filter(ip=ip).exists())
        self.assertEqual(self.client.get(reverse("login"), HTTP_X_FORWARDED_FOR=ip).status_code, 403)
        self.assertEqual(self.client.get(reverse("login"), HTTP_X_FORWARDED_FOR="196.134.135.86").status_code, 200)
        # the admin can lift it
        self.client.force_login(self.admin)
        b = BlockedIP.objects.get(ip=ip)
        self.assertContains(self.client.get(reverse("security")), ip)
        self.client.post(reverse("security"), {"unblock": b.pk})
        self.assertFalse(BlockedIP.objects.exists())
        self.client.logout()
        self.assertEqual(self.client.get(reverse("login"), HTTP_X_FORWARDED_FOR=ip).status_code, 200)

    def test_a_few_not_found_pages_are_fine(self):
        from django.core.cache import cache

        from ..models import BlockedIP
        cache.clear()
        for i in range(5):
            self.client.get(f"/old-link-{i}/", HTTP_X_FORWARDED_FOR="196.134.135.86")
        self.assertFalse(BlockedIP.objects.exists())


class CountryRuleTests(TestCase):
    """«الدول المسموح الدخول منها» for the system, and each account's own rule."""

    IPS = {"41.33.1.2": "EG", "8.8.8.8": "US", "37.224.1.1": "SA"}

    def setUp(self):
        from unittest import mock

        from .. import geo
        from ..models import SecuritySettings
        from ..security import _cache
        SecuritySettings.objects.update(allowed_countries="EG", single_session=False, bot_guard=False,
                                         alert_new_device=False, blocked_networks="")
        _cache["s"] = None
        self.addCleanup(self._reset)

        def fake_country(ip):
            if ip and (ip.startswith("10.") or ip.startswith("100.")):
                return geo.LOCAL
            code = self.IPS.get(ip)
            return {"code": code, "name": geo.country_name(code), "flag": geo.flag(code)} if code else None

        patcher = mock.patch.object(geo, "country", side_effect=fake_country)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.admin = User.objects.create_superuser("boss", "", "Boss.12345678")
        Profile.objects.create(user=self.admin, role="admin")
        self.bm = User.objects.create_user("bm", password="Pw.12345678")
        Profile.objects.create(user=self.bm, role="branch_manager", all_branches=True)

    def _reset(self):
        from ..models import SecuritySettings
        from ..security import _cache
        SecuritySettings.objects.update(allowed_countries="")
        _cache["s"] = None

    def _login(self, username, password, ip, client=None):
        return (client or self.client).post(reverse("login"), {"username": username, "password": password},
                                            HTTP_X_FORWARDED_FOR=ip)

    def _rule(self, rule, countries=""):
        Profile.objects.filter(user=self.bm).update(country_rule=rule, countries=countries)

    def test_system_rule_at_login(self):
        from ..models import LoginEvent
        r = self._login("bm", "Pw.12345678", "8.8.8.8")
        self.assertContains(r, "مسموح له يدخل من")
        self.assertContains(r, "مصر")
        self.assertNotIn("_auth_user_id", self.client.session)
        ev = LoginEvent.objects.get(kind="country")
        self.assertEqual((ev.user, ev.ip), (self.bm, "8.8.8.8"))
        self.assertRedirects(self._login("bm", "Pw.12345678", "41.33.1.2"), "/", fetch_redirect_response=False)

    def test_wrong_password_from_outside_says_wrong_password(self):
        r = self._login("bm", "wrong", "8.8.8.8")
        self.assertContains(r, "كلمة السر غلط")
        self.assertNotContains(r, "مسموح له يدخل من")

    def test_unknown_country_and_local_network_pass(self):
        from django.test import Client
        self.assertRedirects(self._login("bm", "Pw.12345678", "203.0.113.9"), "/", fetch_redirect_response=False)
        self.assertRedirects(self._login("bm", "Pw.12345678", "100.101.1.2", Client()), "/",
                             fetch_redirect_response=False)

    def test_system_admin_always_allowed(self):
        self.assertRedirects(self._login("boss", "Boss.12345678", "8.8.8.8"), "/", fetch_redirect_response=False)
        self.assertEqual(self.client.get(reverse("notifications"), HTTP_X_FORWARDED_FOR="8.8.8.8").status_code, 200)

    def test_user_exceptions(self):
        from django.test import Client
        self._rule("any")
        self.assertRedirects(self._login("bm", "Pw.12345678", "8.8.8.8"), "/", fetch_redirect_response=False)
        self._rule("list", "SA")
        self.assertContains(self._login("bm", "Pw.12345678", "41.33.1.2", Client()), "السعودية")
        self.assertRedirects(self._login("bm", "Pw.12345678", "37.224.1.1", Client()), "/",
                             fetch_redirect_response=False)
        # the system open, one account limited to Egypt
        self._reset()
        self._rule("list", "EG")
        self.assertContains(self._login("bm", "Pw.12345678", "8.8.8.8", Client()), "مسموح له يدخل من")

    def test_session_from_another_country_is_signed_out(self):
        from ..models import LoginEvent
        self._login("bm", "Pw.12345678", "41.33.1.2")
        self.assertEqual(self.client.get(reverse("notifications"), HTTP_X_FORWARDED_FOR="41.33.1.2").status_code, 200)
        r = self.client.get(reverse("notifications"), HTTP_X_FORWARDED_FOR="8.8.8.8")
        self.assertEqual(r.status_code, 403)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertTrue(LoginEvent.objects.filter(kind="country", note__startswith="خرج").exists())

    def test_settings_and_user_form(self):
        from ..models import SecuritySettings
        self.client.force_login(self.admin)
        r = self.client.post(reverse("security"), {"allowed_countries": "EG, XX", "bot_guard": "on"},
                             HTTP_X_FORWARDED_FOR="10.0.0.1")
        self.assertContains(r, "مش كود دولة")
        self.client.post(reverse("security"), {"allowed_countries": "eg sa", "bot_guard": "on"},
                         HTTP_X_FORWARDED_FOR="10.0.0.1")
        self.assertEqual(SecuritySettings.get().allowed_countries, "EG, SA")
        base = {"full_name": "مدير فرع", "username": "bm", "role": "branch_manager", "all_branches": "on",
                "password": "", "is_active": "on"}
        r = self.client.post(reverse("user_edit", args=[self.bm.pk]), {**base, "country_rule": "list", "countries": ""},
                             HTTP_X_FORWARDED_FOR="10.0.0.1")
        self.assertContains(r, "دولة واحدة على الأقل")
        self.client.post(reverse("user_edit", args=[self.bm.pk]), {**base, "country_rule": "list", "countries": "ae"},
                         HTTP_X_FORWARDED_FOR="10.0.0.1")
        p = Profile.objects.get(user=self.bm)
        self.assertEqual((p.country_rule, p.countries), ("list", "AE"))
        page = self.client.get(reverse("security"), HTTP_X_FORWARDED_FOR="10.0.0.1")
        self.assertContains(page, "الإمارات")

    def test_only_a_system_admin_changes_an_accounts_country_rule(self):
        hr = User.objects.create_user("hr", password="Pw.12345678")
        Profile.objects.create(user=hr, role="branch_manager", all_branches=True,
                               caps=["users.view", "users.edit", "view_all"])
        self._rule("list", "EG")
        self.client.force_login(hr)
        r = self.client.post(reverse("user_edit", args=[self.bm.pk]),
                             {"full_name": "مدير فرع 2", "username": "bm", "role": "branch_manager", "all_branches": "on",
                              "password": "", "country_rule": "any", "countries": ""}, HTTP_X_FORWARDED_FOR="41.33.1.2")
        self.assertRedirects(r, reverse("users"), fetch_redirect_response=False)
        self.assertEqual(User.objects.get(pk=self.bm.pk).first_name, "مدير فرع 2")   # the rest of the edit is saved
        self.assertNotContains(self.client.get(reverse("user_edit", args=[self.bm.pk]),
                                               HTTP_X_FORWARDED_FOR="41.33.1.2"), 'name="country_rule"')
        p = Profile.objects.get(user=self.bm)
        self.assertEqual((p.country_rule, p.countries), ("list", "EG"))


class SlidingSessionTests(TestCase):
    """Signed out after 12 hours without using the app, not 12 hours after signing in."""

    def setUp(self):
        self.user = User.objects.create_user("worker", password="x")
        self.client.force_login(self.user)
        from django.contrib.sessions.models import Session
        self.session = lambda: Session.objects.get()
        self.page = reverse("password_change")

    def _age_session(self, hours_left, seen_ago):
        """As if the user signed in long ago: `hours_left` until the session ends, last renewed `seen_ago` s ago."""
        import time
        s = self.client.session
        s["_seen"] = int(time.time()) - seen_ago
        s.save()
        from django.contrib.sessions.models import Session
        Session.objects.update(expire_date=timezone.now() + datetime.timedelta(hours=hours_left))

    def _hours_left(self):
        return (self.session().expire_date - timezone.now()).total_seconds() / 3600

    def test_using_the_app_renews_the_session(self):
        self._age_session(hours_left=1, seen_ago=400)
        self.client.get(self.page)
        self.assertGreater(self._hours_left(), 11.9)
        self.assertEqual(self.client.get(self.page).status_code, 200)   # still signed in

    def test_renewed_at_most_every_few_minutes(self):
        self._age_session(hours_left=1, seen_ago=60)
        self.client.get(self.page)
        self.assertLess(self._hours_left(), 1.1)   # not saved again on this request

    def test_unused_session_still_ends(self):
        self._age_session(hours_left=1, seen_ago=400)
        from django.contrib.sessions.models import Session
        Session.objects.update(expire_date=timezone.now() - datetime.timedelta(seconds=1))
        r = self.client.get(self.page)
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse("login"), r["Location"])
