"""Approval settings, deleted reports, the system log, sign-ins and the server's resources."""
from django.db.models import Q
from django.utils import timezone

from ..api import ApiError, _as_int, _branch, _user
from ..permissions import AREA_LABELS
from .clean import field_rows
from .common import _need, _page, _range

# ---------------------------------------------------------------- approval settings

def data_approval_settings(bqs, user=None):
    """Per report that goes through approval: the steps that are on, each step's time limit, automatic approval,
    who is told at each step and the escalation steps. Needs «إعدادات الاعتماد: يشوف»."""
    from ..models import ApprovalPolicy, report_types
    from .. import alerts
    from ..workflow import audience_label
    _need(user, "approval_settings.view")
    names = lambda codes: [audience_label(c) for c in codes or []]
    # who gets a copy of each alert, for all the reports; a report may have its own choice (pol.routes)
    copied = [a for a in alerts.part("workflow")["alerts"] if a.to is not None]
    everywhere = {a.code: alerts.setting(a.key)["to"] for a in copied}
    out = []
    for k, t in report_types().items():
        pol = ApprovalPolicy.objects.filter(kind=k).first()
        if pol is None:
            continue
        out.append({
            "report": k, "report_label": t.name, "enabled": pol.enabled,
            "steps": {f: getattr(pol, f) for f in ("visit_approval", "capa", "capa_review", "ops_review", "step_in")},
            "photos": {"required_on_problems": pol.require_photo, "required_after_fix": pol.capa_photo,
                       "may_wait_for_the_fix_date_days": pol.photo_later_days},
            "hours": {f: getattr(pol, f) for f in ApprovalPolicy.HOURS}, "working_days_only": pol.working_days,
            "automatic": {"approve": pol.auto_approve, "accept_action": pol.auto_accept,
                          "ops_passes_on": pol.ops_auto_pass},
            "reminders": {"remind_before_hours": pol.capa_remind_hours, "close_after_hours": pol.capa_close_hours,
                          "written_not_sent_hours": pol.capa_unsent_hours},
            "cause_types": pol.cause_types, "send_to_department": pol.dept_routing,
            "branch_picks_department": {"on": pol.dept_choice, "sent_after_review": pol.dept_after_review,
                                        "departments": pol.choice_depts or "all"},
            "department_items": {"sent_to_department": pol.owned_route, "answer_reviewed": pol.owned_review},
            "action_page": {"item_by_item": pol.capa_steps, "owner_and_date_once": pol.capa_shared},
            "finished_items_sent_alone": pol.send_ready, "check_done_next_visit": pol.verify, "effect_days": pol.effect_days,
            "root_cause_after_actions": pol.root_after,
            "repeat_silence": {"visits": pol.habit_count, "in_days": pol.habit_days},
            "ops_reviewers": names(pol.ops_reviewers),
            "told": {a.name: names((pol.routes or {}).get(a.code, everywhere[a.code])) for a in copied},
            "escalations": [{"after_hours": s["hours"], "to": names(s.get("to"))} for s in pol.steps()],
            "escalate_after_rejects": pol.sector_rejects,
            "rejects_told": names((pol.routes or {}).get("rejects_escalation", everywhere["rejects_escalation"])),
            "updated_at": pol.updated_at, "updated_by": _user(pol.updated_by)})
    return {"results": out}


# ---------------------------------------------------------------- deleted reports

def data_trash(bqs, limit=100, offset=0, user=None):
    """Reports moved to «المحذوفات» (newest deletion first). Needs «المحذوفات: يشوف»."""
    from ..models import Evaluation
    from ..permissions import scope_reports
    _need(user, "trash.view")
    qs = Evaluation.all_objects.filter(deleted_at__isnull=False).select_related("branch", "created_by", "deleted_by")
    if user is not None:
        qs = scope_reports(user, qs)   # the same reports as the page
    qs = qs.order_by("-deleted_at")
    limit, offset, rows = _page(qs, limit, offset)
    return {"count": qs.count(), "limit": limit, "offset": offset, "results": [{
        "id": e.pk, "date": e.date, "report": e.kind, "branch": _branch(e.branch), "created_by": _user(e.created_by),
        "deleted_at": e.deleted_at, "deleted_by": _user(e.deleted_by) or e.deleted_by_label} for e in rows]}


def data_deleted_items(bqs, limit=100, offset=0, user=None):
    """Everything else that was deleted (complaints, users, branches, suppliers, photos …), newest first. Needs
    «المحذوفات: يشوف»."""
    from .. import deleted
    _need(user, "trash.view")
    qs = deleted.visible(user).select_related("user").defer("objects_data", "relinks")
    limit, offset, rows = _page(qs, limit, offset)
    return {"count": qs.count(), "limit": limit, "offset": offset, "results": [{
        "id": r.pk, "what": r.model, "name": r.object_label, "deleted_at": r.at,
        "deleted_by": _user(r.user) or r.user_label or "the server", "with_it": r.parts} for r in rows]}


# ---------------------------------------------------------------- system log, sign-ins, server

def data_syslog(bqs, area=None, person=None, q=None, date_from=None, date_to=None, limit=100, offset=0, user=None):
    """Who changed what in users, permissions, items, branches and the settings, and who deleted what
    (newest first). Needs «سجل النظام: يشوف»."""
    from ..models import AuditEntry
    _need(user, "syslog.view")
    qs = AuditEntry.objects.select_related("user")
    if area:
        qs = qs.filter(area=area)
    if (p := _as_int(person, "person")) is not None:
        qs = qs.filter(user_id=p)
    if q:
        qs = qs.filter(Q(object_label__icontains=q) | Q(model__icontains=q) | Q(user_label__icontains=q))
    d_from, d_to = _range(date_from, date_to)
    if d_from:
        qs = qs.filter(at__date__gte=d_from)
    if d_to:
        qs = qs.filter(at__date__lte=d_to)
    limit, offset, rows = _page(qs, limit, offset)
    return {"count": qs.count(), "limit": limit, "offset": offset, "results": [{
        "at": e.at, "by": _user(e.user) or e.user_label or "the server", "action": e.action,
        "action_label": e.get_action_display(), "area": e.area, "area_label": AREA_LABELS.get(e.area, e.area),
        "what": e.model, "object": e.object_label, "changes": e.changes} for e in rows]}


def data_logins(bqs, kind=None, username=None, limit=100, user=None):
    """Sign-ins (and failed ones, blocked bots, new devices) with IP, its country and device; the networks blocked
    now; and the protection settings. Needs «سجل النظام: يشوف»."""
    from .. import geo
    from ..models import BlockedIP, LoginEvent
    from ..security import SecurityForm, country_exceptions, current, device, stopped_accounts
    _need(user, "syslog.view")
    limit = _as_int(limit, "limit") or 100
    if not 1 <= limit <= 500:
        raise ApiError(400, "'limit' must be 1..500")
    qs = LoginEvent.objects.select_related("user")
    if kind:
        qs = qs.filter(kind=kind)
    if username:
        qs = qs.filter(username__icontains=username)
    s = current()
    return {
        "kinds": dict(LoginEvent.KINDS),
        "results": [{"at": e.at, "username": e.username, "name": _user(e.user), "kind": e.kind,
                     "kind_label": e.get_kind_display(), "ip": e.ip, "country": geo.country(e.ip),
                     "device": device(e.agent),
                     "new_device": e.new_device, "note": e.note} for e in qs[:limit]],
        "blocked_now": [{"ip": b.ip, "country": geo.country(b.ip), "until": b.until, "reason": b.reason,
                         "times": b.times}
                        for b in BlockedIP.objects.filter(until__gt=timezone.now())],
        "settings": {"allowed_countries": s.allowed_countries, "blocked_networks": s.blocked_networks, "one_device_per_account": s.single_session,
                     "passkeys": s.passkeys,
                     "alert_new_device": s.alert_new_device, "bot_guard": s.bot_guard,
                     "slow_wait_seconds": s.slow_wait_seconds,
                     "forgiving_login": s.forgiving_login},
        "limits": field_rows(s, SecurityForm.ADVANCED),
        "stopped_accounts": [{"username": u.username, "name": _user(u)} for u in stopped_accounts()],
        "country_exceptions": [{"username": r["user"].username, "name": _user(r["user"]), "rule": r["rule"]}
                               for r in country_exceptions()],
    }


def data_server(bqs, hours=24, user=None):
    """The server now (CPU, memory, disks, temperature, services, backups) and the averages / peaks of the last
    `hours` (6, 24 or 72). Needs «موارد الجهاز: يشوف»."""
    from .. import monitor
    _need(user, "server.view")
    hours = _as_int(hours, "hours") or 24
    if hours not in (6, 24, 72):
        raise ApiError(400, "'hours' must be 6, 24 or 72")
    snap = {**monitor.snapshot(), "backups": monitor.last_backups()}
    hist = monitor.history(hours)
    for c in hist["charts"]:
        c.pop("chart", None)
    return {"now": {k: snap[k] for k in ("cpu", "cores", "load", "load_per_core", "mem", "temp", "power",
                                          "uptime", "disks", "services", "levels", "overall", "overall_text",
                                          "web_mem", "sizes", "backups", "limits") if k in snap},
            "hours": hours, "history": hist}
