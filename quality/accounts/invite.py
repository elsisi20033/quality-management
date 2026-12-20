"""Invite links: an account made without a password, for the person to finish signing up themselves.

The admin makes the account (job, branches, permissions) and sends a link by WhatsApp. The person opens it,
picks their own password and is signed in. The link:
- works once: the token is made from the account's password field, so setting a password kills it;
- ends after PASSWORD_RESET_TIMEOUT (Django's default: 3 days);
- dies when the admin makes a new link (a new random "no password" value is stored, see `start_invite`)."""
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_not_required
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.models import User
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode

from ..models import Profile
from ..permissions import require
from .rules import _guard_admin, _outranks


class InviteTokens(PasswordResetTokenGenerator):
    # its own salt, so an invite token can never be used as a password-reset token (or the other way round)
    key_salt = "quality.accounts.invite"


tokens = InviteTokens()


def invite_days():
    """How many days a link stays good (Django's password-reset timeout, 3 days unless changed in settings)."""
    return max(1, settings.PASSWORD_RESET_TIMEOUT // 86400)


def start_invite(user):
    """Leave the account without a password, waiting for its invite link. Any older link stops working."""
    user.set_unusable_password()
    user.save(update_fields=["password"])
    Profile.objects.filter(user=user).update(awaiting_signup=True, must_change_password=False)


def invite_link(request, user):
    """The full address of this person's invite link."""
    base = (settings.PUBLIC_URL or request.build_absolute_uri("/")).rstrip("/")
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    return base + reverse("invite", args=[uid, tokens.make_token(user)])


def _invited_user(uidb64, token):
    """The account this link is for, or None when the link is wrong, used or too old."""
    try:
        pk = int(urlsafe_base64_decode(uidb64).decode())
    except (TypeError, ValueError, OverflowError, UnicodeDecodeError):
        return None
    user = User.objects.filter(pk=pk, is_active=True, profile__awaiting_signup=True).first()
    if user is None or not tokens.check_token(user, token):
        return None
    return user


@login_not_required
def invite_accept(request, uidb64, token):
    """The page the invite link opens: pick a password, then go straight into the app."""
    from ..security import client_ip, country_refused

    user = _invited_user(uidb64, token)
    if user is None:
        return render(request, "quality/invite.html", {"expired": True})
    # the account's country rule applies here too, the same as on the login page
    names = country_refused(user, client_ip(request))
    if names:
        return render(request, "quality/invite.html", {
            "invited": user, "country_message": f"حسابك مسموح له يدخل من {names} بس. لو انت مسافر كلّم مدير النظام."})
    form = SetPasswordForm(user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        Profile.objects.filter(user=user).update(awaiting_signup=False)
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        messages.success(request, f"أهلاً {user.first_name or user.username}! حسابك جاهز.")
        return redirect("/")
    return render(request, "quality/invite.html", {"invited": user, "form": form})


@require("users.edit")
def user_invite(request, pk):
    """«لينك دعوة جديد»: a fresh link for someone who hasn't signed up yet (the old one stops working)."""
    target = get_object_or_404(User.objects.select_related("profile"), pk=pk)
    _guard_admin(request.user, target)
    if _outranks(target, request.user):
        raise PermissionDenied   # the link would hand the actor this stronger account
    if request.method != "POST":
        return redirect("user_edit", pk=pk)
    if not getattr(getattr(target, "profile", None), "awaiting_signup", False):
        messages.error(request, "الحساب ده سجّل خلاص وعنده كلمة سر.")
        return redirect("user_edit", pk=pk)
    start_invite(target)
    request.session["share_creds"] = {"uid": target.pk, "invite": True}
    return redirect("user_share", pk=pk)
