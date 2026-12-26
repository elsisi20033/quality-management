"""Guessing passwords, scanners and cookies: login_limit.py, security.py, middleware.SecureCookies and
config/proxies.py."""
import datetime

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from config.proxies import networks_in

from .. import security
from ..models import BlockedIP, LoginEvent, SecuritySettings
from .helpers import make_user, setUpModule, tearDownModule  # noqa: F401


class LoginLimitTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user("sara", "quality_manager", "right-pass-1")
        s = SecuritySettings.get()
        s.login_user_limit, s.login_ip_limit = 6, 10
        s.save()

    def try_login(self, ip, name="sara", password="wrong"):
        return self.client.post(reverse("login"), {"username": name, "password": password}, REMOTE_ADDR=ip)

    def failed(self, count, ip, user=None):
        LoginEvent.objects.bulk_create(
            LoginEvent(kind="failed", ip=ip.format(i), user=user, username="x") for i in range(count))

    def test_many_addresses_on_one_account(self):
        self.failed(6, "41.{}.1.1", self.user)
        self.assertContains(self.try_login("50.1.1.1", password="right-pass-1"), "محاولات دخول غلط كتير")

    def test_a_network_used_before_is_not_locked_out(self):
        LoginEvent.objects.create(kind="ok", ip="50.1.1.1", user=self.user, username="sara")
        self.failed(6, "41.{}.1.1", self.user)
        self.assertEqual(self.try_login("50.1.1.1", password="right-pass-1").status_code, 302)

    def test_one_address_on_many_accounts_and_the_setting_is_used(self):
        self.failed(10, "41.1.1.1")
        self.assertContains(self.try_login("41.1.1.1", password="right-pass-1"), "محاولات دخول غلط كتير")
        self.assertEqual(LoginEvent.objects.filter(kind="failed").count(), 10)   # no row for a refused try
        s = SecuritySettings.get()
        s.login_ip_limit = 50
        s.save()
        self.assertEqual(self.try_login("41.1.1.1", password="right-pass-1").status_code, 302)

    def test_old_tries_are_forgotten(self):
        self.failed(10, "41.1.1.1")
        LoginEvent.objects.update(at=timezone.now() - datetime.timedelta(minutes=20))
        self.assertEqual(self.try_login("41.1.1.1", password="right-pass-1").status_code, 302)

    def test_an_unknown_name_is_kept_whole(self):
        self.try_login("41.1.1.1", name="mohamed.elsaeed1")
        self.assertEqual(LoginEvent.objects.get(kind="failed").username, "mohamed.elsaeed1")

    def test_the_setting_hides_an_unknown_name(self):
        s = SecuritySettings.get()
        s.full_failed_name = False
        s.save()
        self.try_login("41.1.1.1", name="MySecret-Pass99")
        event = LoginEvent.objects.get(kind="failed")
        self.assertNotIn("Secret", event.username + event.note)

    def test_the_log_shows_the_name_and_the_username(self):
        self.user.first_name, self.user.last_name = "سارة", "علي"
        self.user.save()
        self.try_login("41.1.1.1")
        self.try_login("41.1.1.1", name="mohamed.elsaeed1")
        self.client.force_login(make_user("boss", "admin"))
        page = self.client.get(reverse("security"))
        self.assertContains(page, "<b>سارة علي</b>")
        self.assertContains(page, "<bdi>sara</bdi>")
        self.assertContains(page, "<bdi>mohamed.elsaeed1</bdi>")
        self.assertContains(page, "مفيش حساب باليوزر ده")

    def test_every_field_is_on_the_form(self):
        form = security.SecurityForm
        self.assertEqual(set(form.base_fields), set(form.BASIC + form.ADVANCED))


class BlockedAddressTests(TestCase):
    def test_signed_in_people_go_on_and_other_sites_pictures_are_not_counted(self):
        cache.clear()
        ip = "41.2.2.2"
        for i in range(25):
            self.client.get(f"/nothing-{i}/", REMOTE_ADDR=ip, HTTP_SEC_FETCH_SITE="cross-site")
        self.assertFalse(BlockedIP.objects.exists())
        BlockedIP.objects.create(ip=ip, until=timezone.now() + datetime.timedelta(hours=1))
        self.assertEqual(self.client.get(reverse("login"), REMOTE_ADDR=ip).status_code, 403)
        self.client.force_login(make_user("omar", "quality_manager"))
        self.assertNotEqual(self.client.get(reverse("notifications"), REMOTE_ADDR=ip).status_code, 403)


class SecureCookieTests(TestCase):
    def test_secure_over_https_only(self):
        for secure in (True, False):
            r = self.client.get(reverse("login"), secure=secure)
            self.assertEqual(bool(r.cookies["csrftoken"]["secure"]), secure)


class ProxyNetworkTests(SimpleTestCase):
    def test_only_the_containers_own_network(self):
        routes = ("Iface Destination Gateway Flags RefCnt Use Metric Mask MTU Window IRTT\n"
                  "eth0 00000000 010012AC 0003 0 0 0 00000000 0 0 0\n"
                  "eth0 000012AC 00000000 0001 0 0 0 0000FFFF 0 0 0\n")
        self.assertEqual(networks_in(routes), ["172.18.0.0/16"])
