"""«بديل الإجازات»: someone who takes a person's approvals while they are away; its own page and permission
(«substitutes»), so an operations manager can set it for their team."""
from django.contrib import messages
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.utils import timezone

from ..permissions import require


def _delegation_context(user):
    """For the user's page: who stands in for them, and whom they stand in for (changed on «بديل الإجازات»)."""
    from ..models import Delegation
    today = timezone.localdate()
    return {
        "delegations": Delegation.objects.filter(absent=user, end__gte=today).select_related("substitute"),
        "acting_for": Delegation.objects.filter(substitute=user, end__gte=today).select_related("absent"),
        "today": today,
    }


def _people(user):
    """Whose substitute this person may set: everyone with «المستخدمين — يعدّل» (or a system admin); otherwise the
    people in the jobs under theirs in the chart (their team, like «فريقي»). System admins only by a system admin."""
    from ..permissions import can, descendants, role_of
    qs = User.objects.filter(is_active=True, profile__isnull=False).select_related("profile")
    if role_of(user) != "admin":
        qs = qs.exclude(profile__role="admin")
        if not can(user, "users.edit"):
            qs = qs.filter(profile__role__in=descendants(role_of(user)) or ["-"])
    return qs.exclude(pk=user.pk).order_by("first_name", "username")


def _name(u):
    return u.first_name or u.username


@require("substitutes.view")
def substitutes(request):
    """«بديل الإجازات»: who takes someone's approval steps (approve, write or review the corrective action) and their
    alerts between two dates. «يعدّل» adds and removes them, for the people this person may set (`_people`)."""
    import datetime

    from ..models import Delegation
    from ..permissions import can
    user, today = request.user, timezone.localdate()
    people = list(_people(user))
    ids = {u.pk for u in people}
    if request.method == "POST":
        if not can(user, "substitutes.edit"):
            raise PermissionDenied
        if request.POST.get("delete"):
            Delegation.objects.filter(pk=request.POST["delete"], absent__in=ids).delete()
            messages.success(request, "اتشال البديل.")
            return redirect("substitutes")
        absent = next((u for u in people if str(u.pk) == request.POST.get("absent")), None)
        # the substitute: someone of the same people, or the manager themselves
        sub = next((u for u in [*people, user] if str(u.pk) == request.POST.get("substitute")), None)
        try:
            start = datetime.date.fromisoformat(request.POST.get("start", ""))
            end = datetime.date.fromisoformat(request.POST.get("end", ""))
        except ValueError:
            start = end = None
        if absent is None or sub is None or sub == absent:
            messages.error(request, "اختار الغايب وبديله (واحد غير التاني).")
        elif not start or not end or end < start:
            messages.error(request, "اكتب من إمتى لحد إمتى (والنهاية بعد البداية).")
        elif end < today:
            messages.error(request, "المدة دي خلصت خلاص.")
        else:
            Delegation.objects.create(absent=absent, substitute=sub, start=start, end=end,
                                      note=request.POST.get("note", "").strip()[:150], created_by=user)
            messages.success(request, f"«{_name(sub)}» هيبقى بديل «{_name(absent)}» من {start} لحد {end}: "
                                      "بياخد خطوات الاعتماد بتاعته وتنبيهاتها.")
        return redirect("substitutes")
    rows = (Delegation.objects.filter(absent__in=ids, end__gte=today).select_related("absent", "substitute")
            .order_by("start", "absent__first_name"))
    return render(request, "quality/substitutes.html", {
        "rows": rows, "people": people, "choices": [*people, user], "today": today,
        "who": request.GET.get("who", ""), "may_edit": can(user, "substitutes.edit"),
    })


def end_delegated_access(user, keep_push=()):
    """A new password cuts off what someone holding the old one could have set up: Claude (MCP) connections and
    phone notifications from other logins (Django already ends the other sessions)."""
    from ..models import OAuthToken, PushSubscription
    OAuthToken.objects.filter(user=user, revoked=False).update(revoked=True)
    PushSubscription.objects.filter(user=user).exclude(pk__in=list(keep_push)).delete()
