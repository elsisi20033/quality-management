"""Phone notifications (Web Push): every in-app notification (the bell) also pops up on the phone like a WhatsApp
message, for whoever turned it on from the bell's page («التنبيهات») on that phone.

Free and with no outside service: the app signs each message with its own key (VAPID, made on first use and kept in
the database) and hands it, encrypted for that phone only (RFC 8291, aes128gcm), to the push service of the phone's
browser (Google for Chrome/Android, Apple for Safari, Mozilla for Firefox), which delivers it. Needs HTTPS (the Funnel
address). On iPhone it only works from the app added to the home screen (iOS 16.4 or later).

Nothing else in the app has to call this: Notification.objects.create()/bulk_create() send the push once the
database transaction commits (see NotificationQuerySet in models/notifications.py), in a background thread so the page isn't held
up. A phone that the push service says is gone (404/410) is forgotten. Each person picks the kinds of notification
that reach the phone (push_kinds.py); the bell shows them all."""
import base64
import json
import logging
import os
import struct
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth.signals import user_logged_out
from django.core.cache import cache
from django.dispatch import receiver
from django.http import HttpResponseBadRequest, JsonResponse
from django.views.decorators.http import require_POST

from .security import current

log = logging.getLogger(__name__)

TTL = 24 * 3600          # the push service keeps a message this long for a phone that's off
TIMEOUT = 10
SESSION_KEY = "push_subs"   # subscriptions made in this login, forgotten at logout



def _app_name():
    """The app's name from «الإعدادات العامة» (read here, not at the top, like the models below)."""
    from .brand import app_name
    return app_name()

def b64u(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64u(text):
    text = text.strip()
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


# ---------- the app's own key (VAPID) ----------

_key_cache = {}


def vapid_key():
    """(private key, public key as base64url). Made once and kept in the database."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    from .models import PushKey

    if "key" in _key_cache:
        return _key_cache["key"]
    row = PushKey.objects.order_by("pk").first()
    if row is None:
        priv = ec.generate_private_key(ec.SECP256R1())
        pem = priv.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                 serialization.NoEncryption()).decode()
        row = PushKey.objects.create(private_pem=pem)
    priv = serialization.load_pem_private_key(row.private_pem.encode(), password=None)
    pub = priv.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    _key_cache["key"] = (priv, b64u(pub))
    return _key_cache["key"]


def subject():
    """Who to contact about these messages: the app's public HTTPS address (Apple wants https: or mailto:)."""
    s = getattr(settings, "PUSH_CONTACT", "") or os.environ.get("PUSH_CONTACT", "")
    if s:
        return s
    url = (getattr(settings, "PUBLIC_URL", "") or "").rstrip("/")
    return url if url.startswith("https://") else "mailto:admin@example.com"


def vapid_header(endpoint, now=None):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

    priv, pub = vapid_key()
    parts = urlsplit(endpoint)
    claims = {"aud": f"{parts.scheme}://{parts.netloc}", "exp": int((now or time.time()) + 12 * 3600),
              "sub": subject()}
    signing = b64u(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode()) + "." + \
        b64u(json.dumps(claims, separators=(",", ":")).encode())
    r, s = decode_dss_signature(priv.sign(signing.encode(), ec.ECDSA(hashes.SHA256())))
    jwt = signing + "." + b64u(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
    return f"vapid t={jwt}, k={pub}"


# ---------- encryption for one phone (RFC 8291 / RFC 8188 aes128gcm) ----------

def _hkdf(salt, ikm, info, length):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(ikm)


def encrypt(payload, p256dh, auth, salt=None, server_key=None):
    """The message body for one subscription. `salt`/`server_key` only for tests (fixed values)."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    ua_pub_bytes = unb64u(p256dh)
    auth_secret = unb64u(auth)
    ua_pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_pub_bytes)
    as_priv = server_key or ec.generate_private_key(ec.SECP256R1())
    as_pub_bytes = as_priv.public_key().public_bytes(serialization.Encoding.X962,
                                                     serialization.PublicFormat.UncompressedPoint)
    shared = as_priv.exchange(ec.ECDH(), ua_pub)
    ikm = _hkdf(auth_secret, shared, b"WebPush: info\x00" + ua_pub_bytes + as_pub_bytes, 32)
    salt = salt or os.urandom(16)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    body = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)   # one record, padding delimiter 2 = last
    return salt + struct.pack("!IB", 4096, len(as_pub_bytes)) + as_pub_bytes + body


# ---------- sending ----------

# the browsers' push services; anything else would let a user point the server at internal addresses
PUSH_HOSTS = ("fcm.googleapis.com", "android.googleapis.com", ".push.services.mozilla.com", ".notify.windows.com",
              "web.push.apple.com", ".push.apple.com")


def push_endpoint_ok(endpoint):
    try:
        u = urlsplit(endpoint)
        host = (u.hostname or "").lower()
    except ValueError:
        return False
    return u.scheme == "https" and u.port in (None, 443) and any(
        host == h or (h.startswith(".") and host.endswith(h)) for h in PUSH_HOSTS)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None   # a push service never redirects; don't follow one anywhere else


_opener = urllib.request.build_opener(_NoRedirect)


def _post(endpoint, data, headers):
    req = urllib.request.Request(endpoint, data=data, headers=headers, method="POST")
    try:
        with _opener.open(req, timeout=TIMEOUT) as resp:
            return resp.status
    except urllib.error.HTTPError as e:
        return e.code


def send_one(sub, message):
    """Send `message` (a dict) to one PushSubscription. Returns the push service's HTTP status (0 = no answer)."""
    from django.utils import timezone

    if not push_endpoint_ok(sub.endpoint):
        sub.delete()   # saved before the push-service check existed
        return 0
    try:
        data = encrypt(json.dumps(message, ensure_ascii=False).encode(), sub.p256dh, sub.auth)
    except ValueError:   # a key that isn't one (saved before it was checked): this phone only, the others go on
        sub.delete()
        return 0
    headers = {"Content-Type": "application/octet-stream", "Content-Encoding": "aes128gcm", "TTL": str(TTL),
               "Urgency": "high", "Authorization": vapid_header(sub.endpoint)}
    try:
        status = _post(sub.endpoint, data, headers)
    except Exception as e:   # no network, DNS, timeout: try again with the next notification
        log.warning("push to %s failed: %s", urlsplit(sub.endpoint).netloc, e)
        return 0
    if status in (404, 410):
        sub.delete()
    elif 200 <= status < 300:
        type(sub).objects.filter(pk=sub.pk).update(last_ok=timezone.now(), fails=0)
    else:
        log.warning("push to %s: HTTP %s", urlsplit(sub.endpoint).netloc, status)
        type(sub).objects.filter(pk=sub.pk).update(fails=sub.fails + 1)
        if sub.fails + 1 >= 20:      # broken for a long time: drop it, the phone signs up again when opened
            sub.delete()
    return status


def full_link(path):
    """The page at the app's public address, so a phone that signed up at an older address still opens the right one."""
    base = (getattr(settings, "PUBLIC_URL", "") or "").rstrip("/")
    return base + path if base.startswith("https://") else path


def message_for(n, unread):
    from django.urls import reverse
    return {"title": _app_name(), "body": n.text, "url": full_link(reverse("notification_open", args=[n.pk])),
            "tag": f"n{n.pk}", "unread": unread}


def deliver(notification_ids):
    """Push these notifications to their users' phones (those with notifications turned on)."""
    from django.db import close_old_connections

    from .models import Notification, PushSubscription

    try:
        notes = list(Notification.objects.filter(pk__in=notification_ids).order_by("created_at", "pk"))
        users = {n.user_id for n in notes}
        subs = {}
        for s in PushSubscription.objects.filter(user_id__in=users, user__is_active=True):
            subs.setdefault(s.user_id, []).append(s)
        from .push_kinds import guess, phone_off
        off = phone_off(subs)   # the kinds each person turned off on the phone
        unread = {}
        for n in notes:
            if n.user_id not in subs or (n.kind or guess(n.url, n.text)) in off.get(n.user_id, ()):
                continue
            if n.user_id not in unread:
                unread[n.user_id] = Notification.objects.filter(user_id=n.user_id, read=False).count()
            for s in subs[n.user_id]:
                send_one(s, message_for(n, unread[n.user_id]))
    except Exception:
        log.exception("push delivery failed")
    finally:
        if getattr(settings, "PUSH_ASYNC", True):
            close_old_connections()


def schedule(notification_ids):
    """Called for new notifications: push them after the transaction commits."""
    from django.db import transaction

    ids = [i for i in notification_ids if i]
    if not ids or not getattr(settings, "PUSH_ENABLED", True):
        return

    def go():
        if getattr(settings, "PUSH_ASYNC", True):
            threading.Thread(target=deliver, args=(ids,), daemon=True, name="push").start()
        else:
            deliver(ids)
    transaction.on_commit(go)


# ---------- the phone signs up / out ----------

def public_key(request):
    return JsonResponse({"key": vapid_key()[1]})


def forget_other_addresses(sub):
    """The app moved to a new address: the browser keeps what was turned on at the old one apart, so the same phone
    would get every message twice, one of them with the old address on it. Signing up at the app's public address
    drops this person's sign-ups from the same kind of device at any other address."""
    from .models import PushSubscription
    from .security import device

    if sub.site != urlsplit(getattr(settings, "PUBLIC_URL", "") or "").netloc:
        return
    for old in PushSubscription.objects.filter(user=sub.user).exclude(site=sub.site):
        if device(old.agent) == device(sub.agent):
            old.delete()


@require_POST
def subscribe(request):
    from cryptography.hazmat.primitives.asymmetric import ec

    from .models import PushSubscription

    try:
        data = json.loads(request.body or b"{}")
        endpoint = data["endpoint"]
        keys = data.get("keys") or {}
        p256dh, auth = keys["p256dh"], keys["auth"]
        if not push_endpoint_ok(endpoint) or len(endpoint) > 1000 or len(unb64u(p256dh)) != 65 \
                or len(unb64u(auth)) != 16:
            raise ValueError
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), unb64u(p256dh))   # ValueError when it isn't a key
    except (ValueError, KeyError, TypeError):
        return HttpResponseBadRequest("bad subscription")
    sub, _ = PushSubscription.objects.update_or_create(
        endpoint=endpoint, defaults={"user": request.user, "p256dh": p256dh, "auth": auth, "fails": 0,
                                     "agent": request.headers.get("user-agent", "")[:200],
                                     "site": request.get_host()})
    forget_other_addresses(sub)
    # the newest phones only: every one of them is sent to, one after the other
    most = current().push_devices
    for old in PushSubscription.objects.filter(user=request.user).exclude(pk=sub.pk).order_by("-pk")[most - 1:]:
        old.delete()
    mine = [i for i in request.session.get(SESSION_KEY, []) if i != sub.pk] + [sub.pk]
    request.session[SESSION_KEY] = mine[-10:]
    return JsonResponse({"ok": True, "devices": request.user.push_subscriptions.count()})


@require_POST
def unsubscribe(request):
    from .models import PushSubscription

    try:
        endpoint = json.loads(request.body or b"{}").get("endpoint", "")
    except ValueError:
        endpoint = ""
    if endpoint:
        PushSubscription.objects.filter(user=request.user, endpoint=endpoint).delete()
    return JsonResponse({"ok": True, "devices": request.user.push_subscriptions.count()})


@require_POST
def test(request):
    """«جرّب»: a test message to this user's phones."""
    from .models import Notification, PushSubscription

    subs = list(PushSubscription.objects.filter(user=request.user))
    if not cache.add(f"push-test:{request.user.pk}", 1, 10):   # one press at a time
        return JsonResponse({"ok": False, "sent": 0}, status=429)
    if not subs:
        return JsonResponse({"ok": False, "sent": 0})
    unread = Notification.objects.filter(user=request.user, read=False).count()
    msg = {"title": _app_name(), "body": "✅ الإشعارات شغالة على الموبايل ده.", "url": full_link("/notifications/"),
           "tag": "test", "unread": unread}
    sent = sum(1 for s in subs if 200 <= send_one(s, msg) < 300)
    return JsonResponse({"ok": sent > 0, "sent": sent})


@receiver(user_logged_out)
def forget_on_logout(sender, request=None, user=None, **kwargs):
    """Logging out stops this phone's notifications for that account (the next person to log in turns them on)."""
    from .models import PushSubscription

    ids = request.session.get(SESSION_KEY) if request is not None else None
    if ids and user is not None:
        PushSubscription.objects.filter(user=user, pk__in=ids).delete()
