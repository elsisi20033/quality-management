"""The page «الدخول بالبصمة أو الوش» (from «حسابي»): the devices a person signs in from this way, adding the one in their
hand and removing one.

Whoever finds an open session must not leave a key of their own in the account. So adding one asks for the password
again, unless the session started a few minutes ago (the minutes are in «الإعدادات › الحماية»); the person gets a
notification each time; and a new password removes the keys of the other devices (accounts/access.py)."""
import time

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.models import User
from django.contrib.auth.signals import user_logged_in
from django.db import transaction
from django.dispatch import receiver
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.crypto import salted_hmac
from django.views.decorators.http import require_POST

from .. import alerts, brand, undo
from ..accounts.password import wrong_password
from ..models import Passkey
from ..push import b64u
from ..security import current, device
from ..workflow import notify
from . import challenge
from .address import can_work, host, offered, origins, port
from .checks import KINDS, check_new_key, read
from .refused import Refused, says_why

SIGNED_IN = "signed_in_at"    # in the session: when it started
THIS_DEVICE = "passkey"       # in the session: the key of the device it is on
OFF = "الدخول بالبصمة أو الوش مقفول من الإعدادات."


@receiver(user_logged_in)
def _remember_when(request, **kwargs):
    if request is not None:
        request.session[SIGNED_IN] = int(time.time())


def _asks_password(request):
    """Did this session start too long ago to add a key without the password?"""
    return time.time() - request.session.get(SIGNED_IN, 0) >= current().passkey_fresh_min * 60


def my_devices(request):
    if not current().passkeys:
        messages.info(request, OFF)
        return redirect("home")
    return render(request, "quality/passkeys/mine.html", {
        "devices": request.user.passkeys.all(), "most": current().passkeys_max, "can_work": can_work(request),
        "asks_password": _asks_password(request), "public_url": settings.PUBLIC_URL})


def _check_allowed(request):
    if not offered(request):
        raise Refused(OFF if not current().passkeys else "بيشتغل على اللينك العام (https) بس.")
    most = current().passkeys_max
    if request.user.passkeys.count() >= most:
        raise Refused(f"أقصى عدد أجهزة للحساب {most}. شيل جهاز مش بتستخدمه الأول.")


def _check_person(request):
    """The password, when the session isn't new."""
    if not _asks_password(request):
        return
    password = request.POST.get("password", "")
    if not password:
        raise Refused("اكتب كلمة السر علشان نتأكد إنه إنت.", password=True)
    if not request.user.check_password(password):
        if wrong_password(request):
            raise Refused("كلمة السر اتكتبت غلط كذا مرة. ادخل تاني.", url=reverse("login"))
        raise Refused("كلمة السر غلط.", password=True)
    request.session.pop("wrong_passwords", None)
    request.session[SIGNED_IN] = int(time.time())


def _purpose(request):
    return f"add-{request.user.pk}"


def _person_number(request):
    """What stands for the person inside the key instead of their name. It is another one on another address, so a key
    made on the staging copy doesn't take the place of the real one on the same phone."""
    text = f"{request.get_host()} {request.user.pk}"
    return b64u(salted_hmac("quality.passkeys.person", text, algorithm="sha256").digest())


@require_POST
@says_why
def add_options(request):
    """Before the device makes its key: may this person add one now, and what the key must be like."""
    _check_allowed(request)
    _check_person(request)
    user = request.user
    # the phone lists its keys by this name: with the port, the staging copy's key is told from the real one
    name = f"{user.username} ({port(request)})" if port(request) else user.username
    return challenge.ask(request, _purpose(request), {
        "rp": {"id": host(request), "name": brand.app_name()},
        "user": {"id": _person_number(request), "name": name, "displayName": user.get_full_name() or user.username},
        "pubKeyCredParams": [{"type": "public-key", "alg": kind} for kind in KINDS],
        "authenticatorSelection": {"authenticatorAttachment": "platform", "residentKey": "preferred",
                                   "userVerification": "required"},
        # a device that is here already says so, and doesn't make a second key
        "excludeCredentials": [{"type": "public-key", "id": x.credential} for x in user.passkeys.all()],
    })


@require_POST
@says_why
def add_device(request):
    """The device has made its key: keep the public one."""
    question, _ = challenge.asked(request, _purpose(request))
    sent = read(request, "id", "client_data", "device_data", "public_key")
    count = check_new_key(sent, question, host(request), origins(request))
    with transaction.atomic():
        User.objects.select_for_update().get(pk=request.user.pk)   # two devices at the same moment: the limit holds
        _check_allowed(request)
        passkey, made = Passkey.objects.get_or_create(credential=b64u(sent["id"]), defaults={
            "user": request.user, "public_key": b64u(sent["public_key"]), "sign_count": count,
            "device": device(request.META.get("HTTP_USER_AGENT", ""))})
        if not made:
            raise Refused("الجهاز ده متضاف قبل كده.")
    request.session[THIS_DEVICE] = passkey.pk
    messages.success(request, "الجهاز اتضاف. المرة الجاية دوس «دخول بالبصمة أو الوش» في صفحة الدخول.")
    notify([request.user], alerts.text("security.passkey", الجهاز=passkey.device), reverse("passkeys"))
    return challenge.done(JsonResponse({"url": reverse("passkeys")}))


@require_POST
def remove_device(request, pk):
    passkey = get_object_or_404(request.user.passkeys, pk=pk)
    passkey.delete()
    undo.deleted(request, f"اتشال «{passkey.device}». مش هيدخل بالبصمة تاني.")
    return redirect("passkeys")
