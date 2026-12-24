"""The stages bar on a report's page: sent, approved, corrective action, operations, reviewed and closed.

Each stage says whether it is done, waiting now, sent back, missed or still to come, and when it was done.
Stages that are switched off in «إعدادات الاعتماد», or that this report doesn't need, are left out.
"""
from .. import workflow

# The report's status -> (the stage it is waiting at, how that stage looks)
WAITING_AT = {
    "pending": ("approval", "wait"),
    "returned": ("approval", "back"),
    "capa": ("capa", "todo"),
    "capa_returned": ("capa", "back"),
    "capa_ops": ("ops", "wait"),
    "capa_review": ("close", "wait"),
}


def stages(e, actions):
    """The report's stages in order: [{"name", "state", "at", "note"}].

    `state` is done / missed / next, or how the current stage looks (wait / todo / back)."""
    pol = workflow.policy(e.kind)
    needs_action = _needs_action(e, actions, pol)
    log = _log_times(e) if needs_action and e.status in ("capa_review", "closed") else {}

    found = [("sent", "اتبعت", e.created_at)]
    if pol.visit_approval or e.approved_by_id or e.auto_approved or e.status in ("pending", "returned"):
        found.append(("approval", "الاعتماد", e.approved_at))
    if needs_action:
        found.append(("capa", "الإجراء", e.capa_submitted_at))
        if _has_operations(e, pol, log):
            found.append(("ops", "التشغيل", log.get("ops_approved") or log.get("ops_auto")))
    found.append(("close", _last_name(e, needs_action, pol, log), e.closed_at))
    return _with_states(e, found, actions)


def _needs_action(e, actions, pol):
    """Whether the report has (or will have) a corrective action from the branch."""
    if e.status in ("pending", "returned"):   # not approved yet: its problems say what will come
        return pol.capa and bool(workflow.problem_lines(e))
    return e.status != "closed" or bool(actions)


def _log_times(e):
    """When operations and the reviewer answered the last corrective action sent, from «سجل التعديلات»: {step: time}.
    These two have no field of their own on the report."""
    if not e.capa_submitted_at:
        return {}
    times = {}
    for change in e.changes.filter(at__gte=e.capa_submitted_at).order_by("at", "id"):
        for detail in change.details:
            if detail.get("kind") == "status":
                times[detail.get("new")] = change.at
    return times


def _has_operations(e, pol, log):
    """Once the report passed operations' turn, the log says whether it really went to them."""
    if e.status in ("capa_review", "closed"):
        return "ops_approved" in log or "ops_auto" in log
    return pol.ops_review or e.status == "capa_ops"


def _last_name(e, needs_action, pol, log):
    if e.status == "closed":
        reviewed = "capa_accepted" in log or "capa_auto" in log
    else:
        reviewed = e.status == "capa_review" or (needs_action and pol.capa_review)
    return "المراجعة والقفل" if reviewed else "القفل"


def _with_states(e, found, actions):
    """Everything before the current stage is done, and everything after it is still to come."""
    current, look = WAITING_AT.get(e.status, (None, ""))
    out, state = [], "done"
    for code, name, at in found:
        if code == current:
            out.append({"name": name, "state": look, "at": None, "note": "رجع للتعديل" if look == "back" else "دلوقتي"})
            state = "next"
        elif state == "next":
            out.append({"name": name, "state": "next", "at": None, "note": ""})
        elif code == "capa" and e.capa_missed:
            out.append({"name": name, "state": "missed", "at": None, "note": "ماتبعتش"})
        elif code == "capa" and not at and any(a.superseded for a in actions):
            out.append({"name": name, "state": "done", "at": None, "note": "قفلته زيارة أحدث"})
        else:
            out.append({"name": name, "state": "done", "at": at, "note": ""})
    return out
