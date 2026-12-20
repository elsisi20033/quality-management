"""«الحماية من البرامج الآلية»: keeps programs that drive a real account (e.g. an AI browser agent polling the
evaluations list and sending alerts) out of the app.

- Blocked networks: any request from them is refused, before the login page.
- One device per account: a new login signs the previous device out (system admins are left alone).
- New device / network alert: the system admins get a notification when an account logs in from a device or
  network it never used before.
- Automatic-use check: every page a signed-in user opens is kept 14 days (PageHit). Many pages in a few seconds,
  or the same kind of visit at a fixed interval for hours, stops the account (is_active off) and alerts the admins.
- Scanners: an address that gets many "not found" answers in a minute is blocked for a day (BlockedIP); nginx
  already drops the usual secret-file paths (.env, .git, .php ...) before Django.
- Countries: the system's allowed countries, or the account's own rule (any country / its own list); checked at login
  and on every page of a browser session. System admins, local / Tailscale addresses and addresses whose country
  isn't known are let through; API keys and Claude (MCP) aren't checked (they come from their own servers).
- Sign-in name: capitals and spaces in what was typed are tidied before the password is checked (login_name.py).
- Every login, failed login, sign-out by another device, refusal and stop is in LoginEvent («سجل الدخول»).
"""
import datetime
import ipaddress
import statistics
import time

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, logout
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.signals import user_logged_in, user_login_failed
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.http import HttpResponseForbidden
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from django.core.cache import cache
from django.core.exceptions import PermissionDenied

from . import geo
from .login_name import tidy
from .models import BlockedIP, LoginEvent, PageHit, SecuritySettings
from .permissions import require, role_of

# no page view: files, background calls, the machine-to-machine doors
NOT_PAGES = ("/static/", "/media/", "/sw.js", "/presence/", "/favicon", "/manifest", "/brand/", "/api/", "/mcp", "/oauth/",
             "/.well-known/", "/shift/", "/team/map/data/", "/push/", "/notifications/count")
# the limits of the automatic-use rules and the scanner block are in SecuritySettings (its page, «متقدم»):
# N pages within S seconds (twice), the same address N times within S seconds, N visits in a row each the same
# time apart (within a slack), N "not found" answers within S seconds from one address → blocked for H hours

_cache = {"at": 0, "s": None}


def current():
    """The settings row (read again every 30 seconds, or at once after a save in this process)."""
    if _cache["s"] is None or time.monotonic() - _cache["at"] > 30:
        _cache["s"], _cache["at"] = SecuritySettings.get(), time.monotonic()
    return _cache["s"]


@receiver(post_save, sender=SecuritySettings)
def _forget(**kwargs):
    _cache["s"] = None


def networks(text):
    """The networks in the settings text (one per line; bad lines are skipped)."""
    out = []
    for line in (text or "").splitlines():
        line = line.split("#")[0].strip()
        if line:
            try:
                out.append(ipaddress.ip_network(line, strict=False))
            except ValueError:
                pass
    return out


def _trusted_proxy(ip):
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(addr in n for n in networks("\n".join(settings.TRUSTED_PROXIES)))


def client_ip(request):
    """The visitor's address. Funnel and nginx append the address they saw to X-Forwarded-For, but the client can
    send its own entries in front, so walk from the right and take the first address that isn't one of our proxies."""
    chain = [x.strip() for x in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",") if x.strip()]
    chain.append(request.META.get("REMOTE_ADDR", ""))
    for ip in reversed(chain):
        if ip and not _trusted_proxy(ip):
            return ip
    return chain[0] or ""


def is_blocked(ip, s=None):
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(addr in n for n in networks((s or current()).blocked_networks))


def net_of(ip):
    """The network a phone or PC usually stays in: /16 for IPv4, /48 for IPv6."""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    return str(ipaddress.ip_network(f"{ip}/{16 if addr.version == 4 else 48}", strict=False))


def device(agent):
    """«Android · Chrome» from a user agent."""
    a = agent or ""
    os_ = next((n for k, n in (("Android", "Android"), ("iPhone", "iPhone"), ("iPad", "iPad"), ("Windows", "Windows"),
                               ("Mac OS", "Mac"), ("CrOS", "ChromeOS"), ("Linux", "Linux")) if k in a), "")
    br = next((n for k, n in (("Edg/", "Edge"), ("OPR/", "Opera"), ("SamsungBrowser", "Samsung"), ("Firefox", "Firefox"),
                              ("Chrome", "Chrome"), ("Safari", "Safari")) if k in a), "")
    return " · ".join(x for x in (os_, br) if x) or (a[:60] or "غير معروف")


def exempt(user):
    return role_of(user) == "admin"


# ── countries ───────────────────────────────────────────────────────────────────────────────────────────────────

def parse_countries(text):
    """'EG, sa' -> ['EG', 'SA']; ValueError naming the codes that aren't countries."""
    codes, bad = [], []
    for part in (text or "").replace("،", ",").replace(" ", ",").split(","):
        code = part.strip().upper()
        if not code:
            continue
        if len(code) == 2 and code.isalpha() and geo.country_name(code) != code:
            if code not in codes:
                codes.append(code)
        else:
            bad.append(part.strip())
    if bad:
        raise ValueError("مش كود دولة: " + "، ".join(bad) + " (اكتب الكود بالإنجليزي، زي EG لمصر)")
    return codes


def countries_text(codes):
    return "، ".join(f"{geo.flag(c)} {geo.country_name(c)}" for c in codes)


def _codes(text):
    try:
        return parse_countries(text)
    except ValueError:
        return []


def allowed_countries(user, s=None):
    """The countries this account may sign in from, or None for anywhere. System admins: anywhere, always."""
    if exempt(user):
        return None
    profile = getattr(user, "profile", None)
    rule = getattr(profile, "country_rule", "") or ""
    if rule == "any":
        return None
    if rule == "list":
        return set(_codes(profile.countries)) or None
    return set(_codes((s or current()).allowed_countries)) or None


def country_refused(user, ip, s=None):
    """None when this account may be used from this address; else the allowed countries' names (for the message).
    A local / Tailscale address, or one whose country isn't known (no database yet), is let through."""
    allowed = allowed_countries(user, s)
    if not allowed:
        return None
    c = geo.country(ip)
    if c is None or not c["code"] or c["code"] in allowed:
        return None
    return countries_text(sorted(allowed))


class CountryAuthenticationForm(AuthenticationForm):
    """The login form, refusing an account whose country rule doesn't allow where the request comes from
    (checked after the password, so the message can name the account's countries). The sign-in name is tidied
    first (capitals, spaces: login_name.py) when the setting is on; what was typed is kept for the sign-in log."""

    def clean_username(self):
        typed = self.cleaned_data.get("username", "")
        name = tidy(typed) if current().forgiving_login else typed
        if self.request is not None and name != typed:
            self.request.typed_username = typed
        return name

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if self.request is None:
            return
        ip = client_ip(self.request)
        names = country_refused(user, ip)
        if names:
            _event("country", self.request, user, note=f"{geo.label(ip) or ip} — المسموح: {names}"[:300])
            self.country_message = f"حسابك مسموح له يدخل من {names} بس. لو انت مسافر كلّم مدير النظام."
            raise forms.ValidationError(self.country_message, code="country")


def _admins():
    User = get_user_model()
    return [u for u in User.objects.filter(is_active=True).select_related("profile") if exempt(u)]


def _alert(key, **values):
    """Send security alert `key` (alerts/security_list.py) to whoever its settings choose."""
    from . import alerts
    from .workflow import notify
    codes = alerts.who(key)
    people = (_admins() if "admins" in codes else []) + alerts.job_people(codes)
    notify(people, alerts.text(key, **values), reverse("security"))


def _name(user):
    return user.get_full_name() or user.first_name or user.username


def _event(kind, request=None, user=None, username="", **extra):
    return LoginEvent.objects.create(
        kind=kind, user=user, username=(user.username if user else username)[:150],
        ip=client_ip(request)[:64] if request else "",
        agent=(request.META.get("HTTP_USER_AGENT", "") if request else "")[:300], **extra)


# ── logins ──────────────────────────────────────────────────────────────────────────────────────────────────────

@receiver(user_logged_in)
def _logged_in(sender, request, user, **kwargs):
    if request is None:
        return
    s = current()
    ip, agent = client_ip(request), request.META.get("HTTP_USER_AGENT", "")
    before = LoginEvent.objects.filter(user=user, kind="ok")
    known = any(net_of(e.ip) == net_of(ip) for e in before.filter(agent=agent[:300]).only("ip")[:200])
    had_any = before.exists()
    _event("ok", request, user, new_device=had_any and not known)
    if s.single_session and not exempt(user):
        if request.session.session_key is None:
            request.session.save()
        from .models import Profile
        Profile.objects.filter(user=user).update(session_key=request.session.session_key)
    if s.alert_new_device and had_any and not known and not exempt(user):
        _alert("security.new_device", الاسم=_name(user), الجهاز=device(agent), العنوان=ip,
               المكان=f" ({geo.label(ip)})" if geo.label(ip) else "")
    PageHit.objects.filter(at__lt=timezone.now() - datetime.timedelta(days=s.keep_hits_days)).delete()


@receiver(user_login_failed)
def _login_failed(sender, credentials, request=None, **kwargs):
    User = get_user_model()
    name = (credentials or {}).get("username", "") or ""
    typed = getattr(request, "typed_username", "")   # set by the login form when it tidied the name
    _event("failed", request, User.objects.filter(username=name).first(), username=name,
           note=f"كتب «{typed}»"[:300] if typed else "")


# ── every request ───────────────────────────────────────────────────────────────────────────────────────────────

def _is_page(request):
    if request.method != "GET" or request.path.startswith(NOT_PAGES):
        return False
    if request.headers.get("X-Requested-With"):
        return False
    if "prefetch" in (request.headers.get("Sec-Purpose", "") + request.headers.get("Purpose", "")).lower():
        return False   # the browser loading a link ahead of a click
    if request.headers.get("Sec-Fetch-Site") in ("cross-site", "same-site"):
        return False   # opened by another site (a link or a popup there): not this person's own browsing
    dest = request.headers.get("Sec-Fetch-Dest")
    if dest == "empty" and request.headers.get("Sec-Fetch-Mode") == "navigate":
        return True    # a page the service worker (sw.js) passes on: it arrives as "empty", but it's still a page
    return dest in (None, "document", "iframe")   # programs that send no Sec-Fetch header count too


def looks_automatic(user, now=None):
    """Why this account's recent page views look like a program, or ""."""
    now = now or timezone.now()
    hits = list(PageHit.objects.filter(user=user, at__gte=now - datetime.timedelta(hours=8))
                .order_by("at").values_list("at", "path"))
    if not hits:
        return ""
    s = current()
    times = [t for t, _ in hits]
    for n, secs in ((s.burst_pages, s.burst_seconds), (s.burst2_pages, s.burst2_seconds)):
        for i in range(len(times) - n + 1):
            if (times[i + n - 1] - times[i]).total_seconds() <= secs:
                return f"فتح {n} صفحات في {secs} ثانية"
    n, secs = s.same_page_count, s.same_page_seconds
    by_path = {}
    for t, p in hits:
        by_path.setdefault(p, []).append(t)
    for p, ts in by_path.items():
        for i in range(len(ts) - n + 1):
            if (ts[i + n - 1] - ts[i]).total_seconds() <= secs:
                return f"فتح نفس الصفحة {n} مرات في {secs} ثانية ({p})"
    starts = [times[0]] + [b for a, b in zip(times, times[1:]) if (b - a).total_seconds() >= s.idle_gap]
    visits = s.periodic_visits
    gaps = [(b - a).total_seconds() for a, b in zip(starts, starts[1:])][-(visits - 1):]
    if len(gaps) == visits - 1 and all(s.periodic_min * 60 <= g <= s.periodic_max * 60 for g in gaps):
        mid = statistics.median(gaps)
        slack = max(s.periodic_slack, mid * s.periodic_slack_pct / 100)
        if all(abs(g - mid) <= slack for g in gaps):
            return f"بيفتح البرنامج كل {round(mid / 60)} دقيقة بالظبط ({visits} مرات ورا بعض)"
    return ""


def stop(user, reason, request=None):
    """Stop the account (it can't log in until a system admin turns it on again) and tell the admins."""
    User = get_user_model()
    User.objects.filter(pk=user.pk).update(is_active=False)   # signed out everywhere: inactive users have no session
    from . import audit
    audit.note("users", "مستخدم", user.username, f"اتوقف تلقائي: {reason}")
    _event("bot", request, user, note=reason[:300])
    ip = client_ip(request) if request else ""
    _alert("security.stopped", الاسم=_name(user), السبب=reason,
           المكان=f" — من {ip} {geo.label(ip)}".rstrip() if ip else "")


class SecurityGuard:
    """Blocked networks, one device per account, page views + automatic-use check (after authentication)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        s = current()
        ip = client_ip(request)
        if not request.path.startswith("/static/") and (
                (s.blocked_networks and is_blocked(ip, s))
                or BlockedIP.objects.filter(ip=ip[:64], until__gt=timezone.now()).exists()):
            if not LoginEvent.objects.filter(kind="blocked", ip=ip[:64],
                                             at__gte=timezone.now() - datetime.timedelta(minutes=10)).exists():
                _event("blocked", request, username=getattr(getattr(request, "user", None), "username", "") or "")
            return HttpResponseForbidden("غير مسموح بالدخول من الشبكة دي.", content_type="text/plain; charset=utf-8")
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and not exempt(user):
            profile = getattr(user, "profile", None)
            # signed in through the browser (not an API key / Claude, which come from their own servers)
            names = request.session.get("_auth_user_id") and country_refused(user, ip, s)
            if names:
                _event("country", request, user, note=f"خرج: {geo.label(ip) or ip} — المسموح: {names}"[:300])
                logout(request)
                return HttpResponseForbidden(f"حسابك مسموح له يدخل من {names} بس.",
                                             content_type="text/plain; charset=utf-8")
            if (s.single_session and profile is not None and profile.session_key
                    and request.session.session_key != profile.session_key):
                _event("kicked", request, user)
                logout(request)
                messages.warning(request, "خرجت من الجهاز ده علشان حسابك اتفتح من جهاز تاني.")
                return redirect("login")
            if _is_page(request):
                # with the query: picking another branch or date on /evaluate/ reloads it, that's not "the same page"
                PageHit.objects.create(user=user, path=request.get_full_path()[:300], ip=ip[:64])
                if s.bot_guard:
                    reason = looks_automatic(user)
                    if reason:
                        stop(user, reason, request)
                        logout(request)
                        return HttpResponseForbidden("الحساب اتوقف: الصفحات بتتفتح بشكل آلي. كلّم مدير النظام.",
                                                     content_type="text/plain; charset=utf-8")
        response = self.get_response(request)
        if response.status_code == 404 and ip and not (user is not None and user.is_authenticated and exempt(user)):
            count_not_found(ip, request.path)
        return response


def count_not_found(ip, path):
    """Many "not found" answers in a short time from one address = a scanner looking for files: block it a day.
    (Counted per gunicorn worker; a scanner sends hundreds, so any worker reaches the limit.)"""
    s = current()
    n, secs = s.scan_404_count, s.scan_404_seconds
    key = f"scan404:{ip}:{int(time.time() // secs)}"
    try:
        hits = cache.incr(key)
    except ValueError:
        cache.set(key, 1, secs * 2)
        hits = 1
    if hits != n:
        return
    until = timezone.now() + datetime.timedelta(hours=s.scan_block_hours)
    b, made = BlockedIP.objects.get_or_create(ip=ip[:64], defaults={"until": until, "reason": f"{n} صفحة مش موجودة في {secs} ثانية (آخرها {path[:120]})"})
    if not made:
        BlockedIP.objects.filter(pk=b.pk).update(until=until, times=b.times + 1,
                                                 reason=f"{n} صفحة مش موجودة في {secs} ثانية (آخرها {path[:120]})")
    LoginEvent.objects.create(kind="blocked", ip=ip[:64], note=f"اتمنع {s.scan_block_hours} ساعة: سكانر ({path[:200]})")


# ── settings page ───────────────────────────────────────────────────────────────────────────────────────────────

class SecurityForm(forms.ModelForm):
    BASIC = ["forgiving_login", "single_session", "alert_new_device", "bot_guard", "allowed_countries",
             "blocked_networks"]
    # the limits of the checks, shown folded under «متقدم»
    ADVANCED = ["burst_pages", "burst_seconds", "burst2_pages", "burst2_seconds", "same_page_count",
                "same_page_seconds", "idle_gap", "periodic_visits", "periodic_min", "periodic_max", "periodic_slack",
                "periodic_slack_pct", "scan_404_count", "scan_404_seconds", "scan_block_hours", "keep_hits_days"]

    class Meta:
        model = SecuritySettings
        fields = ["forgiving_login", "single_session", "alert_new_device", "bot_guard", "allowed_countries",
                  "blocked_networks",
                  "burst_pages", "burst_seconds", "burst2_pages", "burst2_seconds", "same_page_count",
                  "same_page_seconds", "idle_gap", "periodic_visits", "periodic_min", "periodic_max",
                  "periodic_slack", "periodic_slack_pct", "scan_404_count", "scan_404_seconds", "scan_block_hours",
                  "keep_hits_days"]
        widgets = {"blocked_networks": forms.Textarea(attrs={"rows": 4, "dir": "ltr", "class": "input"}),
                   "allowed_countries": forms.TextInput(attrs={"dir": "ltr", "class": "input", "placeholder": "EG"})}

    def clean_allowed_countries(self):
        try:
            return ", ".join(parse_countries(self.cleaned_data["allowed_countries"]))
        except ValueError as e:
            raise forms.ValidationError(str(e))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in self.ADVANCED:
            self.fields[name].widget.attrs.update({"class": "input num", "inputmode": "numeric"})
            self.fields[name].required = False   # left empty: keeps what it was

    def basic(self):
        return [self[name] for name in self.BASIC]

    def advanced(self):
        return [self[name] for name in self.ADVANCED]

    def clean(self):
        data = super().clean()
        for name in self.ADVANCED:
            if data.get(name) is None and name not in self.errors:
                data[name] = getattr(self.instance, name)
        if data.get("periodic_min") and data.get("periodic_max") and data["periodic_min"] > data["periodic_max"]:
            self.add_error("periodic_max", "لازم تكون أكبر من «من».")
        return data

    def clean_blocked_networks(self):
        text = self.cleaned_data["blocked_networks"]
        bad = []
        for line in text.splitlines():
            line = line.split("#")[0].strip()
            if line:
                try:
                    ipaddress.ip_network(line, strict=False)
                except ValueError:
                    bad.append(line)
        if bad:
            raise forms.ValidationError("مش عنوان أو شبكة صح: " + "، ".join(bad))
        return text


@require("syslog.view")
def security_page(request):
    s = SecuritySettings.get()
    if request.method == "POST" and role_of(request.user) != "admin":
        raise PermissionDenied   # syslog.view is a read-only permission; changing the guard is for system admins
    if request.method == "POST" and request.POST.get("unblock"):
        BlockedIP.objects.filter(pk=request.POST["unblock"]).delete()
        messages.success(request, "اتلغى المنع.")
        return redirect("security")
    form = SecurityForm(request.POST or None, instance=s)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "اتحفظت إعدادات الحماية.")
        return redirect("security")
    rows = LoginEvent.objects.select_related("user")
    kind, who = request.GET.get("kind", ""), request.GET.get("user", "").strip()
    if kind:
        rows = rows.filter(kind=kind)
    if who:
        rows = rows.filter(username__icontains=who)
    rows = list(rows[:300])
    for e in rows:
        e.device = device(e.agent)
        e.country = geo.country(e.ip)
    auto_blocked = list(BlockedIP.objects.filter(until__gt=timezone.now()))
    for b in auto_blocked:
        b.country = geo.country(b.ip)
    stopped = get_user_model().objects.filter(is_active=False, login_events__kind="bot").distinct()
    exceptions = []
    for u in (get_user_model().objects.filter(profile__country_rule__in=["any", "list"])
              .select_related("profile").order_by("first_name", "username")):
        rule = ("من أي دولة" if u.profile.country_rule == "any"
                else countries_text(_codes(u.profile.countries)) or "من أي دولة")
        exceptions.append({"user": u, "rule": rule, "admin": exempt(u)})
    return render(request, "quality/security.html", {
        "form": form, "rows": rows, "kinds": LoginEvent.KINDS, "f": {"kind": kind, "user": who},
        "stopped": stopped, "auto_blocked": auto_blocked, "geo_credit": geo.ATTRIBUTION,
        "country_exceptions": exceptions, "allowed_now": countries_text(_codes(s.allowed_countries)),
        "can_edit": role_of(request.user) == "admin",
    })
