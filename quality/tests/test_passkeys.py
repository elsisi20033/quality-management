"""«الدخول بالبصمة أو الوش» (quality/passkeys/): adding a device, signing in with it, everything that must be refused, and
what a new password or the settings do to it. A real browser does the same in test_passkeys_browser.py."""
import hashlib
import json
import secrets
import time
from unittest import mock
from urllib.parse import urlsplit

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from ..models import AuditEntry, LoginEvent, Notification, Passkey, Profile, SecuritySettings
from ..passkeys.challenge import COOKIE
from ..push import b64u, unb64u
from .helpers import make_user, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

PASSWORD = "right-pass-1"
ANDROID = "Mozilla/5.0 (Linux; Android 15) AppleWebKit/537.36 Chrome/140.0 Mobile Safari/537.36"


class PretendPhone:
    """Makes a key and signs with it, the way a phone does after it has seen the finger. Each test may bend a part of it:
    `origin` (the address the browser says), `host` (the address the key is for), `flags` (0x05: someone was there, and
    it was them) and `count`."""

    def __init__(self, kind="phone"):
        from cryptography.hazmat.primitives.asymmetric import ec, rsa
        self.kind = kind
        self.key = {"phone": lambda: ec.generate_private_key(ec.SECP256R1()),
                    "windows": lambda: rsa.generate_private_key(65537, 2048),
                    "weak": lambda: rsa.generate_private_key(65537, 1024),
                    "other": lambda: ec.generate_private_key(ec.SECP384R1())}[kind]()
        self.id = secrets.token_bytes(32)
        self.origin, self.host, self.flags, self.count = "https://testserver", None, 0x05, 0

    def _browser(self, kind, challenge):
        return json.dumps({"type": kind, "challenge": challenge, "origin": self.origin}).encode()

    def _device(self, flags, new_key=b""):
        host = self.host or urlsplit(self.origin).hostname
        return hashlib.sha256(host.encode()).digest() + bytes([flags]) + self.count.to_bytes(4, "big") + new_key

    def made(self, question):
        """What the browser sends after the phone made its key."""
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        new_key = bytes(16) + len(self.id).to_bytes(2, "big") + self.id + b"the key again, in another shape"
        return {"id": b64u(self.id), "client_data": b64u(self._browser("webauthn.create", question["challenge"])),
                "device_data": b64u(self._device(self.flags | 0x40, new_key)),
                "public_key": b64u(self.key.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo))}

    def signed(self, question):
        """What the browser sends after the phone signed in."""
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec, padding
        client, device = self._browser("webauthn.get", question["challenge"]), self._device(self.flags)
        how = ([ec.ECDSA(hashes.SHA256())] if self.kind == "phone" else [padding.PKCS1v15(), hashes.SHA256()])
        signature = self.key.sign(device + hashlib.sha256(client).digest(), *how)
        return {"id": b64u(self.id), "client_data": b64u(client), "device_data": b64u(device), "signature": b64u(signature)}


class PasskeyCase(TestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user("sara", "quality_manager", PASSWORD)
        self.phone = PretendPhone()
        self.client = Client(HTTP_USER_AGENT=ANDROID)

    def settings(self, **values):
        s = SecuritySettings.get()
        for name, value in values.items():
            setattr(s, name, value)
        s.save()

    def post(self, name, data=None, *args, **extra):
        return self.client.post(reverse(name, args=args), data or {}, secure=True, **extra)

    def add(self, phone=None, **bent):
        """The signed-in person adds a device; `bent` replaces parts of what the browser sends."""
        question = self.post("passkey_options").json()
        return self.post("passkey_add", {**(phone or self.phone).made(question), **bent})

    def enter(self, phone=None, **bent):
        """The button on the sign-in page."""
        question = self.post("passkey_login_options").json()
        return self.post("passkey_login", {**(phone or self.phone).signed(question), **bent})

    def signed_in(self):
        return "_auth_user_id" in self.client.session

    def refused(self, answer, words):
        self.assertEqual(answer.status_code, 422, answer.content.decode())
        self.assertIn(words, " ".join(answer.json()["errors"]))


class AddTests(PasskeyCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)

    def test_adds_the_device_and_tells_the_person(self):
        self.assertEqual(self.add().json(), {"url": reverse("passkeys")})
        kept = Passkey.objects.get()
        self.assertEqual((kept.user, kept.device, kept.credential), (self.user, "Android · Chrome", b64u(self.phone.id)))
        self.assertIn("Android · Chrome", Notification.objects.get(user=self.user).text)
        self.assertEqual(AuditEntry.objects.get(model="جهاز بيدخل بالبصمة").action, "add")
        page = self.client.get(reverse("passkeys"), secure=True)
        self.assertContains(page, "الجهاز اتضاف")
        self.assertContains(page, "Android · Chrome")

    def test_the_question_names_the_person_only_to_their_own_phone(self):
        question = self.post("passkey_options").json()
        self.assertEqual(question["rp"]["id"], "testserver")
        self.assertEqual(question["user"]["name"], "sara")
        self.assertNotIn(str(self.user.pk).encode(), [unb64u(question["user"]["id"])])
        self.assertEqual(question["authenticatorSelection"]["userVerification"], "required")

    def test_the_staging_copy_does_not_take_the_place_of_the_real_one(self):
        """Two copies of the app on one address, told apart by the port: a phone keeps one key per person number."""
        real, staging = [self.post("passkey_options", SERVER_PORT=port).json()["user"] for port in ("443", "8101")]
        self.assertNotEqual(real["id"], staging["id"])
        self.assertEqual((real["name"], staging["name"]), ("sara", "sara (8101)"))

    def old_session(self):
        session = self.client.session
        session["signed_in_at"] = int(time.time()) - 16 * 60
        session.save()

    def test_an_older_session_needs_the_password(self):
        self.old_session()
        self.assertContains(self.client.get(reverse("passkeys"), secure=True), 'data-password>')
        answer = self.post("passkey_options")
        self.refused(answer, "اكتب كلمة السر")
        self.assertTrue(answer.json()["password"])
        self.assertNotIn(COOKIE, self.client.cookies)
        self.refused(self.post("passkey_options", {"password": "wrong"}), "كلمة السر غلط")
        self.assertEqual(self.post("passkey_options", {"password": PASSWORD}).status_code, 200)
        self.assertEqual(self.add().status_code, 200)   # not asked again a moment later

    def test_how_long_is_a_setting(self):
        self.settings(passkey_fresh_min=0)
        self.refused(self.post("passkey_options"), "اكتب كلمة السر")
        self.settings(passkey_fresh_min=30)
        self.old_session()
        self.assertEqual(self.post("passkey_options").status_code, 200)

    def test_guessing_the_password_signs_out(self):
        self.old_session()
        for _ in range(4):
            self.refused(self.post("passkey_options", {"password": "guess"}), "كلمة السر غلط")
        self.assertEqual(self.post("passkey_options", {"password": PASSWORD}).status_code, 200)   # starts the count again
        self.old_session()
        for _ in range(4):
            self.refused(self.post("passkey_options", {"password": "guess"}), "كلمة السر غلط")
        answer = self.post("passkey_options", {"password": "guess"})
        self.assertEqual(answer.json()["url"], reverse("login"))
        self.assertFalse(self.signed_in())

    def test_no_more_devices_than_the_settings_allow(self):
        self.settings(passkeys_max=2)
        self.assertEqual([self.add(PretendPhone()).status_code for _ in range(2)], [200, 200])
        self.refused(self.post("passkey_options"), "أقصى عدد أجهزة للحساب 2")

    def test_the_same_device_twice(self):
        self.add()
        self.refused(self.add(), "متضاف قبل كده")
        self.assertEqual(self.post("passkey_options").json()["excludeCredentials"],
                         [{"type": "public-key", "id": b64u(self.phone.id)}])

    def test_what_is_not_right_is_not_kept(self):
        def bent(**values):
            phone = PretendPhone(values.pop("kind", "phone"))
            for name, value in values.items():
                setattr(phone, name, value)
            return phone
        for name, phone, more in [
            ("another site", bent(origin="https://evil.test"), {}),
            ("another site showing ours", bent(origin="https://testserver.evil.test", host="testserver"), {}),
            ("a key for another address", bent(host="evil.test"), {}),
            ("the finger wasn't seen", bent(flags=0x01), {}),
            ("another key's number", bent(), {"id": b64u(b"x" * 32)}),
            ("not a key", bent(), {"public_key": b64u(b"hello")}),
            ("nonsense", bent(), {"client_data": b64u(b"[1]"), "device_data": "é"}),
            ("a weak key", bent(kind="weak"), {}),
            ("a kind we didn't ask for", bent(kind="other"), {}),
        ]:
            with self.subTest(name):
                self.refused(self.add(phone, **more), "معرفناش نتأكد")
        self.assertFalse(Passkey.objects.exists())

    def test_a_question_asked_for_signing_in_does_not_add_a_key(self):
        """Anyone gets one from the sign-in page: with an old session it would go round the password."""
        self.old_session()
        question = self.post("passkey_login_options").json()
        self.refused(self.post("passkey_add", self.phone.made(question)), "الوقت عدّى")
        self.assertFalse(Passkey.objects.exists())

    def test_removes_their_own_device_only(self):
        self.add()
        other = Passkey.objects.create(user=make_user("omar", "inspector"), credential="x", public_key="x", device="iPhone")
        self.assertEqual(self.post("passkey_remove", None, other.pk).status_code, 404)
        self.assertRedirects(self.post("passkey_remove", None, self.user.passkeys.get().pk), reverse("passkeys"),
                             fetch_redirect_response=False)
        self.assertEqual(list(Passkey.objects.all()), [other])
        self.client.logout()
        self.refused(self.enter(), "مبقاش متضاف")


class SignInTests(PasskeyCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)
        self.add()
        self.client.logout()
        LoginEvent.objects.all().delete()

    def test_signs_in_and_goes_on_to_the_page_asked_for(self):
        answer = self.enter(next="/help/")
        self.assertEqual(answer.json(), {"url": "/help/"})
        self.assertEqual(self.client.session["_auth_user_id"], str(self.user.pk))
        event = LoginEvent.objects.get()
        self.assertEqual((event.kind, event.user, event.note), ("ok", self.user, "بالبصمة أو الوش"))
        self.assertIsNotNone(Passkey.objects.get().last_used_at)
        self.assertEqual(self.client.cookies[COOKIE].value, "")   # the question is gone

    def test_a_windows_computer_signs_in_too(self):
        laptop = PretendPhone("windows")
        self.client.force_login(self.user)
        self.assertEqual(self.add(laptop).status_code, 200)
        self.client.logout()
        self.assertEqual(self.enter(laptop).status_code, 200)

    def test_never_sent_to_another_site(self):
        self.assertEqual(self.enter(next="https://evil.test/").json(), {"url": "/"})

    def test_what_is_not_right_does_not_sign_in(self):
        self.phone.count = 7
        self.enter()
        self.client.logout()
        LoginEvent.objects.all().delete()
        for name, reason, change in [
            ("another site", "من عنوان تاني", {"origin": "https://evil.test", "host": "testserver"}),
            ("a key for another address", "مفتاح عنوان تاني", {"host": "evil.test"}),
            ("the finger wasn't seen", "الجهاز ماتأكدش", {"flags": 0x01}),
            ("another key", "التوقيع غلط", {"key": PretendPhone().key}),
            ("a copied key", "عدّاد الجهاز رجع لورا", {"count": 7}),
        ]:
            with self.subTest(name):
                was = {part: getattr(self.phone, part) for part in ("count", *change)}
                self.phone.count = 8
                for part, value in change.items():
                    setattr(self.phone, part, value)
                self.refused(self.enter(), "معرفناش نتأكد")
                event = LoginEvent.objects.first()
                self.assertEqual((event.kind, event.user), ("passkey", self.user))
                self.assertIn(reason, event.note)
                self.assertFalse(self.signed_in())
                for part, value in was.items():
                    setattr(self.phone, part, value)
        self.phone.count = 8
        self.assertEqual(self.enter().status_code, 200)   # and the real one still does

    def test_the_same_answer_does_not_come_in_twice(self):
        question = self.post("passkey_login_options").json()
        cookie, answer = self.client.cookies[COOKIE].value, self.phone.signed(question)
        self.assertEqual(self.post("passkey_login", answer).status_code, 200)
        self.client.logout()
        self.client.cookies[COOKIE] = cookie
        self.refused(self.post("passkey_login", answer), "الوقت عدّى")
        self.assertFalse(self.signed_in())

    def test_a_question_is_good_for_a_few_minutes_and_one_browser(self):
        question = self.post("passkey_login_options").json()
        answer = self.phone.signed(question)
        with mock.patch("django.core.signing.time.time", return_value=time.time() + 301):
            self.refused(self.post("passkey_login", answer), "الوقت عدّى")
        self.client = Client(HTTP_USER_AGENT=ANDROID)   # another browser never got this question
        self.refused(self.post("passkey_login", answer), "الوقت عدّى")

    def test_a_removed_device_is_told_to_forget(self):
        Passkey.objects.all().delete()
        answer = self.enter()
        self.refused(answer, "مبقاش متضاف")
        self.assertTrue(answer.json()["forget"])
        self.assertFalse(LoginEvent.objects.exists())

    def test_a_stopped_account_stays_out(self):
        User.objects.filter(pk=self.user.pk).update(is_active=False)
        self.refused(self.enter(), "حسابك موقوف")
        self.assertFalse(self.signed_in())

    def test_the_allowed_countries_hold(self):
        from .. import geo
        self.settings(allowed_countries="EG")
        with mock.patch.object(geo, "country", return_value={"code": "US", "name": "أمريكا", "flag": ""}):
            self.refused(self.enter(), "حسابك مسموح له يدخل من")
        self.assertEqual(LoginEvent.objects.first().kind, "country")
        self.assertFalse(self.signed_in())

    def test_one_device_per_account_holds(self):
        self.settings(single_session=True)
        first = Client(HTTP_USER_AGENT="Mozilla/5.0 (Windows NT 10.0) Chrome/140.0")
        first.post(reverse("login"), {"username": "sara", "password": PASSWORD}, secure=True)
        self.assertEqual(self.enter().status_code, 200)
        self.assertRedirects(first.get(reverse("help"), secure=True), reverse("login"), fetch_redirect_response=False)
        self.assertEqual(LoginEvent.objects.filter(kind="kicked").count(), 1)

    def test_a_temporary_password_is_still_changed_first(self):
        Profile.objects.filter(user=self.user).update(must_change_password=True)
        self.enter()
        self.assertRedirects(self.client.get(reverse("help"), secure=True), reverse("password_change"),
                             fetch_redirect_response=False)


class NewPasswordTests(PasskeyCase):
    def test_changing_it_keeps_only_the_device_in_hand(self):
        self.client.force_login(self.user)
        self.add(PretendPhone())   # a tablet, or whoever had the old password
        self.add()
        self.client.logout()
        self.enter()
        page = self.client.post(reverse("password_change"), {
            "old_password": PASSWORD, "new_password1": "A-new-pass-77", "new_password2": "A-new-pass-77"}, secure=True, follow=True)
        self.assertContains(page, "الأجهزة التانية مبقتش تدخل بالبصمة")
        self.assertEqual(Passkey.objects.get().credential, b64u(self.phone.id))
        # and from a session the password opened, none is known to be in hand
        self.client = Client(HTTP_USER_AGENT=ANDROID)
        self.client.post(reverse("login"), {"username": "sara", "password": "A-new-pass-77"}, secure=True)
        page = self.client.post(reverse("password_change"), {
            "old_password": "A-new-pass-77", "new_password1": "Another-pass-88", "new_password2": "Another-pass-88"},
            secure=True, follow=True)
        self.assertContains(page, "أجهزتك مبقتش تدخل بالبصمة")
        self.assertFalse(Passkey.objects.exists())

    def test_nothing_is_said_when_there_was_nothing_to_remove(self):
        self.client.force_login(self.user)
        self.add()
        page = self.client.post(reverse("password_change"), {
            "old_password": PASSWORD, "new_password1": "A-new-pass-77", "new_password2": "A-new-pass-77"}, secure=True, follow=True)
        self.assertNotContains(page, "مبقتش تدخل بالبصمة")
        self.assertEqual(Passkey.objects.count(), 1)

    def test_a_password_from_the_admin_and_a_stopped_account_remove_them_all(self):
        from ..accounts import close_account
        self.client.force_login(self.user)
        for take_away in (lambda user: (user.set_password("Given-pass-55"), user.save()), close_account):
            self.add(PretendPhone())
            take_away(User.objects.get(pk=self.user.pk))
            self.assertFalse(Passkey.objects.exists())
            self.client.force_login(User.objects.get(pk=self.user.pk))


class WhereItShowsTests(PasskeyCase):
    BUTTON, LINK = "دخول بالبصمة أو الوش", 'href="/passkeys/"'

    def test_the_button_and_the_link_are_there_over_https(self):
        self.assertContains(self.client.get(reverse("login"), secure=True), self.BUTTON)
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse("help"), secure=True), self.LINK)

    def test_not_where_a_browser_cannot_do_it(self):
        """Over http, or on an address made of numbers."""
        for how in ({}, {"secure": True, "SERVER_NAME": "192.168.1.10"}):
            with self.subTest(how), override_settings(ALLOWED_HOSTS=["testserver", "192.168.1.10"]):
                client = Client()
                self.assertNotContains(client.get(reverse("login"), **how), self.BUTTON)
                self.assertEqual(client.post(reverse("passkey_login_options"), **how).status_code, 422)
                client.force_login(self.user)
                self.assertNotContains(client.get(reverse("help"), **how), self.LINK)
                self.assertContains(client.get(reverse("passkeys"), **how), "اللينك العام (https) بس")
                self.assertEqual(client.post(reverse("passkey_options"), **how).status_code, 422)

    def test_the_switch_in_the_settings(self):
        self.client.force_login(self.user)
        self.add()
        self.settings(passkeys=False)
        self.assertNotContains(self.client.get(reverse("help"), secure=True), self.LINK)
        self.assertRedirects(self.client.get(reverse("passkeys"), secure=True), reverse("home"), fetch_redirect_response=False)
        self.refused(self.post("passkey_options"), "مقفول من الإعدادات")
        self.client.logout()
        self.assertNotContains(self.client.get(reverse("login"), secure=True), self.BUTTON)
        self.refused(self.post("passkey_login_options"), "مقفول من الإعدادات")
        self.settings(passkeys=True)   # and back: the devices added before still work
        self.assertEqual(self.enter().status_code, 200)

    def test_the_settings_page_changes_it(self):
        admin = User.objects.create_superuser("boss", "", "Boss.12345678")
        Profile.objects.create(user=admin, role="admin")
        self.client.force_login(admin)
        self.assertContains(self.client.get(reverse("security"), secure=True), "الدخول بالبصمة أو الوش")
        self.client.post(reverse("security"), {"passkeys_max": "3", "passkey_fresh_min": "5"}, secure=True)
        s = SecuritySettings.get()
        self.assertEqual((s.passkeys, s.passkeys_max, s.passkey_fresh_min), (False, 3, 5))

    def test_the_last_sign_in_is_on_the_page(self):
        self.client.force_login(self.user)
        self.add()
        self.assertContains(self.client.get(reverse("passkeys"), secure=True), "ولسه مادخلتش بيه")
        Passkey.objects.update(last_used_at=timezone.now())
        self.assertContains(self.client.get(reverse("passkeys"), secure=True), "وآخر دخول بيه")
