"""Small pages: the home page (where each person lands), the dashboard, privacy and help."""

from django.contrib.auth.decorators import login_not_required
from django.shortcuts import redirect, render
from django.utils import timezone

from ..permissions import (
    allowed_branches,
    can,
    dashboard_scope,
    kinds_seen,
    landing,
    role_caps,
    role_of,
    roles,
    unapproved_hidden,
)


@login_not_required
def privacy(request):
    """Public privacy policy (Google needs its link to publish the Drive-backup sign-in app)."""
    return render(request, "quality/privacy.html")


def home(request):
    """The page this person opens on: chosen on their user page or their job (see permissions.landing)."""
    return redirect(landing(request.user))


def dashboard_view(request):
    from .. import dashboard, dashboard_details, dashboard_layout, claims, early, owned, report_days
    from ..complaints import complaints_instead
    if go := complaints_instead(request, "dashboard"):   # the «💬 الشكاوى» tab
        return go
    from ..reminders import due_today
    branches = allowed_branches(request.user)
    kinds = kinds_seen(request.user)
    if not kinds:
        branches = branches.none()
    data = dashboard.build(branches, request.GET, timezone.localdate(), hide=unapproved_hidden(request.user),
                           kinds=kinds, authors_of=lambda kind: dashboard_scope(request.user, kind))
    everyone = data["authors"] is None   # the parts below count everyone's reports, not one team's
    data["same"] = dashboard_details.same_view(data)   # for the links behind the numbers
    data["capa"] = _capa_follow(request.user, data) if everyone else None
    data["owned"] = owned.dashboard_parts(data, hide=unapproved_hidden(request.user)) if everyone else []   # e.g. delivery items
    data["moved"] = (owned.dashboard_moved(data, request.user, hide=unapproved_hidden(request.user))   # from the claims
                     if everyone else [])
    data["days"] = report_days.dashboard_card(request.user, data)   # was it done every day / this week
    data["blocks"] = dashboard_layout.blocks(data)   # the parts of the page, in the order of the settings
    data["due"] = due_today(request.user, branches.filter(active=True)) if can(request.user, "due_watch.view") else []
    data["claims"] = claims.dashboard_card(request.user)   # faults waiting on maintenance, or on the branch
    data["early"] = early.dashboard_card(request.user)   # branches whose rating dropped or complaints rose
    if can(request.user, "server.view"):
        from ..monitor import alerts, backup_alerts, drive_alerts
        data["server_alerts"] = alerts()
        data["drive_alerts"] = drive_alerts()
        data["backup_alerts"] = backup_alerts()
    return render(request, "quality/dashboard.html", data)


def _capa_follow(user, data):
    """«متابعة الإجراءات التصحيحية» for the dashboard's period and branches: when it's switched on in «الإعدادات
    العامة», and only for who sees the corrective-action board of «الاعتماد» (the quality manager and the managers
    with jobs under theirs)."""
    from .. import capa_follow
    from ..approval import _sees_board
    from ..general import current
    if not current().dash_capa or not _sees_board(user):
        return None
    return capa_follow.follow(data["branch_ids"], data["start"], data["end"], data["report"])


def help_page(request):
    """System guide, showing only the sections the user's role can use."""
    mine = role_of(request.user)
    roles_ = [{"label": r.name, "me": code == mine,
               "caps": [c in role_caps(code) for c in ("report.quality.edit", "view_all", "items.edit",
                                                       "visit_date.edit", "users.edit")]}
              for code, r in roles().items()]
    from ..oauth import resource_url
    return render(request, "quality/help.html", {"roles": roles_, "mcp_url": resource_url()})
