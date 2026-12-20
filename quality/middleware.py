import ipaddress
import time

from django.conf import settings
from django.http import Http404


def _from_internet(request):
    """Funnel passes on whatever Host the client sends, so the host name alone can't tell a public request:
    the client's real address can (LAN, loopback and the tailnet's 100.64/10 aren't global)."""
    from .security import client_ip
    try:
        return ipaddress.ip_address(client_ip(request)).is_global
    except ValueError:
        return True


class PublicHostGuard:
    """On public (Funnel) host names: hide Django admin; it stays usable on the LAN / tailnet."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        host = request.get_host().split(":")[0].lower()
        public = any(host == h.lower() for h in getattr(settings, "PUBLIC_HOSTS", []))
        request.is_public_host = public
        if request.path.startswith("/admin/") and (public or _from_internet(request)):
            raise Http404
        return self.get_response(request)


class ForcePasswordChange:
    """Users with a temporary password must change it before using the app."""

    ALLOWED = ("/password/", "/logout/", "/static/", "/login/")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and not request.path.startswith(self.ALLOWED):
            profile = getattr(user, "profile", None)
            if profile is not None and profile.must_change_password:
                from django.shortcuts import redirect
                return redirect("password_change")
        return self.get_response(request)


class SlidingSession:
    """Signed in until SESSION_COOKIE_AGE passes *without using the app* (not since the login): any request of a
    signed-in user renews the session. At most every few minutes, so it isn't a database write on every request.
    A page left in the background sends nothing (the heartbeat and location only run while it's on screen)."""

    EVERY = 300   # seconds

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and request.session.session_key:
            now = int(time.time())
            if now - request.session.get("_seen", 0) >= self.EVERY:
                request.session["_seen"] = now   # the session is saved again: new expiry date and cookie
        return self.get_response(request)
