"""Guessing passwords on the sign-in page. django-axes stops one name from one address after a few wrong passwords; the
limits here stop what gets around that (SecuritySettings, «الحماية وسجل الدخول › متقدم»):

- one address trying many accounts («أقصى محاولات غلط من نفس العنوان»);
- many addresses trying one account («أقصى محاولات غلط على الحساب»). A network the account signed in from before isn't
  counted or stopped, so nobody can lock a colleague out of their own phone or office.

It is the first of AUTHENTICATION_BACKENDS, so it covers every page that takes a password."""
import datetime

from django.core.exceptions import PermissionDenied
from django.utils import timezone

from .models import LoginEvent


def limited(request, username, s=None):
    """Are there too many wrong passwords lately, from this address or on this account?"""
    from .security import client_ip, current, net_of
    s = s or current()
    ip = client_ip(request)[:64]
    lately = LoginEvent.objects.filter(kind="failed",
                                       at__gte=timezone.now() - datetime.timedelta(minutes=s.login_window_min))
    if lately.filter(ip=ip).count() >= s.login_ip_limit:
        return True
    tries = lately.filter(user__username=username)
    if tries.count() < s.login_user_limit:
        return False
    known = {net_of(x) for x in LoginEvent.objects.filter(kind="ok", user__username=username)
             .order_by().values_list("ip", flat=True).distinct()}
    if net_of(ip) in known:
        return False
    return sum(net_of(x) not in known for x in tries.values_list("ip", flat=True)) >= s.login_user_limit


class LoginLimit:
    """Only refuses. It has no `get_user`, so the account itself always comes from the backends after it."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        if request is not None and username and limited(request, username):
            request.login_limited = True   # the sign-in page says why (security.py)
            raise PermissionDenied
        return None
