"""Sending a person their sign-in details by WhatsApp: a temporary password, or an invite link."""
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache

from ..permissions import require
from .rules import _guard_admin, _outranks


def _whatsapp_number(phone):
    """Egyptian numbers: 01xxxxxxxxx -> 201xxxxxxxxx. Returns digits only, or '' if unusable."""
    digits = "".join(ch for ch in (phone or "") if ch.isdigit())
    if digits.startswith("00"):
        digits = digits[2:]
    if len(digits) == 11 and digits.startswith("01"):
        digits = "2" + digits
    return digits if 10 <= len(digits) <= 15 else ""


@never_cache   # it shows a password or an invite link: nothing of it stays in the browser
@require("users.edit")
def user_share(request, pk):
    from urllib.parse import quote

    from django.conf import settings

    target = get_object_or_404(User.objects.select_related("profile"), pk=pk)
    _guard_admin(request.user, target)   # the account may have been given a stronger job since it was made
    if _outranks(target, request.user):
        raise PermissionDenied
    creds = request.session.get("share_creds")
    if not creds or creds.get("uid") != target.pk:
        return render(request, "quality/user_share.html", {"obj": target, "expired": True})
    if request.method == "POST":   # "done" button: forget the password
        request.session.pop("share_creds", None)
        return redirect("users")
    link = settings.PUBLIC_URL or request.build_absolute_uri("/")
    name = target.first_name or target.username
    invite = None
    if creds.get("invite"):
        from .invite import invite_days, invite_link
        invite = invite_link(request, target)
        text = (f"أهلاً {name} 👋\n"
                f"اتعملك حساب على سيستم «إدارة الجودة».\n\n"
                f"افتح اللينك ده واختار كلمة السر بتاعتك، وبعدها هتدخل على طول:\n{invite}\n\n"
                f"👤 اسم الدخول: {target.username}\n"
                f"⏳ اللينك ده بيشتغل مرة واحدة بس، ولمدة {invite_days()} أيام.\n\n"
                # the invite link dies after its first use, so the app's own address goes with it
                f"📌 لينك البرنامج (احتفظ بيه، وادخل منه في أي وقت بعد كده):\n{link}")
    else:
        text = (f"أهلاً {name} 👋\n"
                f"اتعملك حساب على سيستم «إدارة الجودة».\n\n"
                f"🔗 اللينك:\n{link}\n"
                f"👤 اسم الدخول: {target.username}\n"
                f"🔑 كلمة السر المؤقتة: {creds['pwd']}\n\n"
                f"أول ما تدخل هيطلب منك تغيّر كلمة السر لكلمة سر خاصة بيك.")
    number = _whatsapp_number(getattr(getattr(target, "profile", None), "phone", ""))
    wa = f"https://wa.me/{number}?text={quote(text)}" if number else f"https://wa.me/?text={quote(text)}"
    return render(request, "quality/user_share.html", {
        "obj": target, "pwd": creds.get("pwd"), "invite": invite, "invite_days": invite_days() if invite else None, "link": link, "text": text, "wa": wa, "number": number,
    })
