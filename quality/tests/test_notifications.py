"""Notifications in the app and on the phone (push)."""
from unittest import mock  # noqa: E402

from django.contrib.auth.models import User
from django.test import override_settings
from django.urls import reverse

from .. import push  # noqa: E402
from .helpers import LoggedIn, _ua_keys, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class NotificationActionsTests(LoggedIn):
    """The bell's page: each notification is marked read / unread or deleted (swiped on the phone);
    two buttons mark all read and delete all."""

    def setUp(self):
        from ..models import Notification
        self.N = Notification
        self.a = Notification.objects.create(user=self.admin_user, text="أ", url="/trash/")
        self.b = Notification.objects.create(user=self.admin_user, text="ب")
        other = User.objects.create_user("other", password="x")
        self.theirs = Notification.objects.create(user=other, text="مش ليك")

    def act(self, n, action, **headers):
        return self.client.post(reverse("notification_action", args=[n.pk, action]), **headers)

    def test_mark_read_unread_and_delete(self):
        r = self.act(self.a, "read", HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.json(), {"ok": True, "unread": 1})
        self.a.refresh_from_db(); self.assertTrue(self.a.read)
        self.act(self.a, "unread")
        self.a.refresh_from_db(); self.assertFalse(self.a.read)
        r = self.act(self.b, "delete", HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.json()["unread"], 1)
        self.assertFalse(self.N.objects.filter(pk=self.b.pk).exists())
        page = self.client.get(reverse("notifications"))
        self.assertContains(page, "اسحب التنبيه")
        self.assertContains(page, reverse("notification_action", args=[self.a.pk, "delete"]))

    def test_only_own_and_post_only(self):
        self.assertEqual(self.act(self.theirs, "delete").status_code, 404)
        self.assertEqual(self.client.get(reverse("notification_open", args=[self.theirs.pk])).status_code, 404)
        self.client.get(reverse("notification_action", args=[self.a.pk, "delete"]))
        self.assertTrue(self.N.objects.filter(pk=self.a.pk).exists())
        self.assertEqual(self.act(self.a, "boom").status_code, 404)

    def test_open_without_link_goes_back_to_list(self):
        self.assertRedirects(self.client.get(reverse("notification_open", args=[self.b.pk])), reverse("notifications"))
        self.b.refresh_from_db(); self.assertTrue(self.b.read)

    def test_bulk_read_and_clear(self):
        self.client.post(reverse("notifications_bulk", args=["read"]))
        self.assertFalse(self.N.objects.filter(user=self.admin_user, read=False).exists())
        self.N.objects.create(user=self.admin_user, text="جديد")
        self.client.post(reverse("notifications_bulk", args=["clear"]))
        self.assertFalse(self.N.objects.filter(user=self.admin_user).exists())   # read and unread alike
        self.assertTrue(self.N.objects.filter(pk=self.theirs.pk).exists())


@override_settings(PUSH_ASYNC=False)
class PushTests(LoggedIn):
    def setUp(self):
        push._key_cache.clear()

    def test_rfc8291_example(self):
        """The message encryption gives exactly the example of RFC 8291 (appendix A)."""
        from cryptography.hazmat.primitives.asymmetric import ec
        as_priv = ec.derive_private_key(int.from_bytes(push.unb64u("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big"),
                                        ec.SECP256R1())
        out = push.encrypt(b"When I grow up, I want to be a watermelon",
                           "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
                           "BTBZMqHH6r4Tts7J_aSIgg", salt=push.unb64u("DGv6ra1nlYgDCS1FRnbzlw"), server_key=as_priv)
        self.assertEqual(push.b64u(out),
                         "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6"
                         "TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")

    def test_vapid_header_is_signed_with_the_app_key(self):
        import json as _json

        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
        h = push.vapid_header("https://fcm.googleapis.com/fcm/send/abc")
        jwt, k = h[len("vapid t="):].split(", k=")
        head, claims, sig = jwt.split(".")
        self.assertEqual(_json.loads(push.unb64u(claims))["aud"], "https://fcm.googleapis.com")
        pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), push.unb64u(k))
        raw = push.unb64u(sig)
        pub.verify(encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")),
                   f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256()))
        # the same key every time (kept in the database)
        push._key_cache.clear()
        self.assertEqual(push.vapid_key()[1], k)
        self.assertEqual(self.client.get("/push/key/").json()["key"], k)

    def _subscribe(self, endpoint="https://fcm.googleapis.com/fcm/send/xyz"):
        _, p256dh, auth = _ua_keys()
        return self.client.post("/push/subscribe/", {"endpoint": endpoint, "keys": {"p256dh": p256dh, "auth": auth}},
                                content_type="application/json")

    def test_subscribe_and_unsubscribe(self):
        from ..models import PushSubscription
        self.assertEqual(self._subscribe().json()["devices"], 1)
        self.assertEqual(self._subscribe().json()["devices"], 1)            # same phone again: no duplicate
        bad = self.client.post("/push/subscribe/", {"endpoint": "http://x", "keys": {}}, content_type="application/json")
        self.assertEqual(bad.status_code, 400)
        self.client.post("/push/unsubscribe/", {"endpoint": "https://fcm.googleapis.com/fcm/send/xyz"},
                         content_type="application/json")
        self.assertFalse(PushSubscription.objects.exists())

    def test_logout_forgets_this_phone(self):
        from ..models import PushSubscription
        self._subscribe()
        self.client.post(reverse("logout"))
        self.assertFalse(PushSubscription.objects.exists())

    def test_new_notifications_are_pushed(self):
        from ..models import Notification, PushSubscription
        from ..workflow import notify
        self._subscribe()
        self._subscribe("https://web.push.apple.com/gone")
        calls = []

        def fake_post(endpoint, data, headers):
            calls.append((endpoint, headers))
            return 410 if "apple" in endpoint else 201
        with mock.patch.object(push, "_post", side_effect=fake_post):
            with self.captureOnCommitCallbacks(execute=True):
                notify([self.admin_user], "تقرير جديد مستني اعتمادك", "/approvals/")
            with self.captureOnCommitCallbacks(execute=True):
                Notification.objects.create(user=self.admin_user, text="تاني")
        self.assertEqual(len(calls), 3)    # 2 phones, then only the one still there
        self.assertEqual(calls[0][1]["Content-Encoding"], "aes128gcm")
        self.assertTrue(calls[0][1]["Authorization"].startswith("vapid t="))
        sub = PushSubscription.objects.get()
        self.assertIn("fcm", sub.endpoint)
        self.assertIsNotNone(sub.last_ok)

    def test_message_reaches_the_phone_decrypted(self):
        """What the phone gets back after decrypting: the notification's text and link."""
        import json as _json

        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        from ..models import Notification, PushSubscription
        ua_priv, p256dh, auth = _ua_keys()
        PushSubscription.objects.create(user=self.admin_user, endpoint="https://fcm.googleapis.com/x", p256dh=p256dh,
                                        auth=auth)
        got = []
        with mock.patch.object(push, "_post", side_effect=lambda e, d, h: got.append(d) or 201):
            with self.captureOnCommitCallbacks(execute=True):
                n = Notification.objects.create(user=self.admin_user, text="⏰ الإجراء التصحيحي متأخر", url="/capa/1/")
        data = got[0]
        salt, idlen = data[:16], data[20]
        as_pub = data[21:21 + idlen]
        shared = ua_priv.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_pub))
        ikm = push._hkdf(push.unb64u(auth), shared, b"WebPush: info\x00" + push.unb64u(p256dh) + as_pub, 32)
        cek = push._hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
        nonce = push._hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
        plain = AESGCM(cek).decrypt(nonce, data[21 + idlen:], None)
        msg = _json.loads(plain.rstrip(b"\x00")[:-1])
        self.assertEqual(msg["body"], "⏰ الإجراء التصحيحي متأخر")
        self.assertEqual(msg["url"], reverse("notification_open", args=[n.pk]))
        self.assertEqual(msg["unread"], 1)

    def _sign_up(self, end, host, agent):
        _, p256dh, auth = _ua_keys()
        r = self.client.post("/push/subscribe/", {"endpoint": f"https://fcm.googleapis.com/fcm/send/{end}",
                                                  "keys": {"p256dh": p256dh, "auth": auth}},
                             content_type="application/json", HTTP_HOST=host, HTTP_USER_AGENT=agent)
        self.assertEqual(r.status_code, 200)

    @override_settings(PUBLIC_URL="https://new.example.com/", ALLOWED_HOSTS=["*"])
    def test_moving_to_a_new_address_drops_the_old_one(self):
        """The same computer signed up at the old address and at the new one gets each message once, from the new."""
        from ..models import PushSubscription
        edge, phone = "Mozilla/5.0 (Windows NT 10.0) Chrome/158 Edg/158", "Mozilla/5.0 (Linux; Android 10) Chrome/159"
        self._sign_up("old-pc", "old.example.com", edge)
        self._sign_up("before", "old.example.com", edge)
        PushSubscription.objects.filter(endpoint__endswith="before").update(site="")   # from before `site` was kept
        self._sign_up("old-phone", "old.example.com", phone)
        self._sign_up("new-pc", "new.example.com", edge.replace("158", "159"))
        self._sign_up("new-pc-2", "new.example.com", edge)       # a second computer at the new address: both stay
        left = {s.endpoint.rsplit("/", 1)[1] for s in PushSubscription.objects.all()}
        self.assertEqual(left, {"old-phone", "new-pc", "new-pc-2"})   # the phone hasn't moved yet: it still gets its own
        self._sign_up("old-pc", "old.example.com", edge)         # the old address never drops the new one
        self.assertEqual(PushSubscription.objects.count(), 4)

    def test_messages_open_the_public_address(self):
        from ..models import Notification
        n = Notification.objects.create(user=self.admin_user, text="x")
        path = reverse("notification_open", args=[n.pk])
        with self.settings(PUBLIC_URL="https://new.example.com/"):
            self.assertEqual(push.message_for(n, 1)["url"], "https://new.example.com" + path)
        with self.settings(PUBLIC_URL=""):
            self.assertEqual(push.message_for(n, 1)["url"], path)

    def test_page_has_the_switch(self):
        r = self.client.get(reverse("notifications"))
        self.assertContains(r, 'id="pushCard"')
        self.assertContains(r, "push.js?v=")
        self.assertIn("addEventListener('push'", self.client.get("/sw.js").content.decode())


@override_settings(PUSH_ASYNC=False)
class PhoneKindsTests(LoggedIn):
    """Each person picks the kinds of notification that reach the phone; all are on at first, the bell keeps all."""

    def setUp(self):
        push._key_cache.clear()

    def test_kinds_are_found(self):
        from ..models import Notification
        from ..push_kinds import guess
        self.assertEqual(guess("/complaints/5/", "💬 شكوى"), "complaints")
        self.assertEqual(guess("/evaluations/5/capa/", "اكتب الإجراء"), "capa")
        self.assertEqual(guess("/evaluations/5/", "اتعمدت"), "approval")
        self.assertEqual(guess("/evaluations/5/", "📍 حفظ بعيد"), "location")
        self.assertEqual(guess("/evaluate/", "⏰ لسه متعملش"), "reminders")
        self.assertEqual(guess("", "حاجة"), "other")
        n = Notification.objects.create(user=self.admin_user, text="x", url="/plan/?week=2026-12-14")
        self.assertEqual(n.kind, "plan")

    def test_all_on_at_first_then_pick(self):
        r = self.client.get(reverse("notifications"))
        self.assertContains(r, "أنواع الإشعارات على الموبايل")
        self.assertContains(r, 'name="kind" value="complaints" checked')   # all on at first
        self.client.post(reverse("notification_kinds"), {"kind": ["approval", "capa"]})
        from ..models import Profile
        off = Profile.objects.get(user=self.admin_user).push_off
        self.assertIn("complaints", off)
        self.assertNotIn("capa", off)
        self.assertNotContains(self.client.get(reverse("notifications")), 'value="complaints" checked')

    def test_turned_off_kind_stays_off_the_phone(self):
        from ..models import Notification
        _, p256dh, auth = _ua_keys()
        self.client.post("/push/subscribe/", {"endpoint": "https://fcm.googleapis.com/fcm/send/xyz",
                                              "keys": {"p256dh": p256dh, "auth": auth}}, content_type="application/json")
        self.client.post(reverse("notification_kinds"), {"kind": ["capa"]})   # everything else off
        calls = []
        with mock.patch.object(push, "_post", side_effect=lambda e, d, h: calls.append(e) or 201):
            with self.captureOnCommitCallbacks(execute=True):
                Notification.objects.create(user=self.admin_user, text="💬 شكوى", url="/complaints/1/")
            with self.captureOnCommitCallbacks(execute=True):
                Notification.objects.create(user=self.admin_user, text="اكتب الإجراء", url="/evaluations/1/capa/")
        self.assertEqual(len(calls), 1)   # only the corrective action
        self.assertEqual(self.admin_user.notifications.count(), 2)   # the bell has both

    def test_only_the_kinds_their_permissions_bring(self):
        from ..models import Branch, Profile
        from ..push_kinds import CODES, possible
        self.assertEqual(possible(self.admin_user), set(CODES))   # the system admin: everything
        b = Branch.objects.create(name="البحر")
        bm = User.objects.create_user("bm", password="x")
        Profile.objects.create(user=bm, role="branch_manager").branches.set([b])
        got = possible(bm)
        self.assertIn("capa", got)
        self.assertIn("complaints", got)          # complaints of their branch
        self.assertNotIn("security", got)
        self.assertNotIn("location", got)
        self.client.force_login(bm)
        page = self.client.get(reverse("notifications")).content.decode()
        self.assertIn('value="capa"', page)
        self.assertNotIn('value="security"', page)
        # saving turns off only what was offered: a kind they can't get keeps its earlier choice
        Profile.objects.filter(user=bm).update(push_off=["security"])
        self.client.post(reverse("notification_kinds"), {"kind": ["capa"]})
        off = Profile.objects.get(user=bm).push_off
        self.assertIn("security", off)
        self.assertIn("complaints", off)
        self.assertNotIn("capa", off)

