"""«دخول بالبصمة أو الوش» on the sign-in page: the device signs a random text, and the public key kept for it says whose
device it is. What comes after is the same as after a right password: a stopped account, the allowed countries, one
device per account, the alert about a new device and the sign-in log (security.py)."""
from django.contrib.auth import login
from django.contrib.auth.decorators import login_not_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_POST

from ..models import Passkey
from ..push import b64u, unb64u
from ..security import CountryAuthenticationForm, _event
from ..tracking import _back
from . import challenge
from .address import host, offered, origins
from .checks import DOUBT, OLD, check_sign_in, read
from .mine import OFF, THIS_DEVICE
from .refused import Refused, says_why

PURPOSE = "sign-in"
UNKNOWN = ("الجهاز ده مبقاش متضاف (اتشال، أو كلمة السر اتغيرت). "
           "ادخل بكلمة السر، ومن «حسابي» دوس «ضيف بصمة الجهاز ده».")


def _check_on(request):
    if not offered(request):
        raise Refused(OFF)


@login_not_required
@require_POST
@says_why
def sign_in_options(request):
    """What the device has to sign. Nobody is named yet: the phone knows which keys it has for this address."""
    _check_on(request)
    return challenge.ask(request, PURPOSE, {"rpId": host(request), "userVerification": "required"})


def _use(request, pk, sent):
    """Check the device's answer, and note that its key was used now, so the same answer can't come in twice."""
    question, when = challenge.asked(request, PURPOSE)
    with transaction.atomic():
        passkey = Passkey.objects.select_for_update().filter(pk=pk).first()
        if passkey is None:   # removed at this very moment
            raise Refused(UNKNOWN, forget=True)
        count = check_sign_in(sent, unb64u(passkey.public_key), question, host(request), origins(request))
        if passkey.last_used_at and when <= passkey.last_used_at.timestamp():
            raise Refused(OLD, "رد قديم اتبعت تاني")
        if (count or passkey.sign_count) and count <= passkey.sign_count:
            raise Refused(DOUBT, "عدّاد الجهاز رجع لورا: ممكن المفتاح يكون اتنسخ")
        Passkey.objects.filter(pk=pk).update(sign_count=count, last_used_at=timezone.now())


def _check_may_enter(request, user):
    """The same as after a right password: a stopped account, or a country that isn't allowed."""
    if not user.is_active:
        raise Refused("حسابك موقوف. كلّم مدير النظام.")
    try:
        CountryAuthenticationForm(request).confirm_login_allowed(user)
    except ValidationError as why:
        raise Refused(" ".join(why.messages))


@login_not_required
@require_POST
@says_why
def sign_in(request):
    """What the device signed: its owner is signed in, and the page is told where to go."""
    _check_on(request)
    sent = read(request, "id", "client_data", "device_data", "signature")
    passkey = Passkey.objects.select_related("user").filter(credential=b64u(sent["id"])).first()
    if passkey is None:
        raise Refused(UNKNOWN, forget=True)   # the phone may forget it too
    try:
        _use(request, passkey.pk, sent)
    except Refused as why:
        _event("passkey", request, passkey.user, note=why.reason[:300])
        raise
    _check_may_enter(request, passkey.user)
    request.signed_in_by = "بالبصمة أو الوش"   # for the sign-in log
    login(request, passkey.user, backend="django.contrib.auth.backends.ModelBackend")
    request.session[THIS_DEVICE] = passkey.pk
    return challenge.done(JsonResponse({"url": _back(request)}))
