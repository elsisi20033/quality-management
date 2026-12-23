"""Corrective actions and objections to a rating, and their photos."""
from ..api import ApiError, _as_int, _branch, _reports, _user
from .common import _page, _range

# ---------------------------------------------------------------- corrective actions and objections

def action_json(a, photo_ref):
    """One corrective action (and the objection to the item's rating, if any)."""
    out = {
        "answer": a.mode or a.answer or "waiting",   # action | dept (put on another department) | dispute
        "cause": a.cause, "root_cause": a.root_cause, "immediate": a.immediate, "preventive": a.preventive, "owner": a.owner, "due": a.due,
        "review": a.review or "waiting", "review_label": a.get_review_display() if a.review else "لسه",
        "review_note": a.review_note, "updated_by": _user(a.updated_by), "updated_at": a.updated_at,
        "photos_after_fix": [photo_ref(p) for p in a.fix_photos],
    }
    out["cause_type"] = a.cause_type.name if a.cause_type else None
    if a.mode == "dept":   # «المشكلة تبع إدارة تانية»
        out["put_on_department"] = {"name": a.picked_dept.name if a.picked_dept else None, "reason": a.dept_reason}
    if a.dept:   # sent to a department: by its cause type, or by the branch's choice
        out["department"] = {"name": a.dept.name, "sent_at": a.dept_at, "reply": a.dept_reply,
                             "answered_by": _user(a.dept_by), "answered_at": a.dept_done_at}
    if a.verify:   # «اتنفذ فعلاً؟», checked in a later visit
        out["done_check"] = {"result": a.verify, "label": a.get_verify_display(), "note": a.verify_note,
                             "by": _user(a.verify_by), "at": a.verify_at, "visit": a.verify_in_id}
    if a.dispute:
        out["dispute"] = {"status": a.dispute, "label": a.get_dispute_display(), "reason": a.dispute_reason,
                          "photos": [photo_ref(p) for p in a.dispute_photos],
                          "proposed_rating": a.dispute_rating, "rating_before": a.dispute_old,
                          "reply": a.dispute_reply, "by": _user(a.dispute_by), "at": a.dispute_at,
                          "decided_by": _user(a.dispute_decided_by), "decided_at": a.dispute_decided_at,
                          "rejected_by_operations": _user(a.countered_by)}
    out["sent_at"] = a.sent_at
    out["closed_unanswered"] = a.unanswered          # the last deadline passed with this item not finished
    out["photo_after_fix_due"] = a.due if a.photo_owed else None   # sent before its fix date; the photo is to come
    if a.superseded:   # closed by a newer visit of the branch: recurring there, or fixed by then
        out["settled_by_newer_visit"] = {"result": a.superseded, "label": a.superseded_text(),
                                         "visit": a.superseded_by_id}
    return out


def approval_json(e):
    """The approval procedure of one report: status, who approved, rejections, corrective-action stage."""
    if not e.status:
        return None
    return {"status": e.status, "label": e.status_label, "deadline": e.deadline, "stage_since": e.stage_at,
            "approved_by": _user(e.approved_by), "approved_at": e.approved_at, "auto_approved": e.auto_approved,
            "returns": e.returns, "last_return_reason": e.return_reason, "capa_rejects": e.capa_rejects,
            "capa_submitted_at": e.capa_submitted_at, "capa_auto_accepted": e.capa_auto,
            "capa_missed": e.capa_missed, "closed_at": e.closed_at,
            "escalation_steps_sent": e.escalation}


ACTION_STATES = {"open": "not reviewed yet", "accepted": "accepted by the reviewer",
                 "rejected": "sent back by the reviewer", "disputed": "the item's rating was objected to"}


def data_actions(bqs, branch=None, date_from=None, date_to=None, state=None, limit=100, offset=0, report=None,
                 user=None, photo_ref=None):
    """Corrective actions of the reports the caller may read (newest report first), each with its problem item."""
    from ..models import CorrectiveAction
    photo_ref = photo_ref or (lambda p: p.pk)
    evs = _reports(bqs, user)
    if report:
        evs = evs.filter(kind=report)
    if (b := _as_int(branch, "branch")) is not None:
        evs = evs.filter(branch_id=b)
    d_from, d_to = _range(date_from, date_to)
    if d_from:
        evs = evs.filter(date__gte=d_from)
    if d_to:
        evs = evs.filter(date__lte=d_to)
    qs = (CorrectiveAction.objects.filter(evaluation__in=evs)
          .select_related("evaluation__branch", "line", "updated_by", "dispute_by", "dispute_decided_by",
                          "cause_type", "picked_dept", "dept", "dept_by", "verify_by")
          .prefetch_related("photos").order_by("-evaluation__date", "evaluation_id", "line_id"))
    if state:
        if state not in ACTION_STATES:
            raise ApiError(400, "'state' must be one of: " + ", ".join(ACTION_STATES))
        qs = qs.exclude(dispute="") if state == "disputed" else qs.filter(review="" if state == "open" else state)
    limit, offset, rows = _page(qs, limit, offset)
    return {"count": qs.count(), "limit": limit, "offset": offset, "states": ACTION_STATES, "results": [{
        "evaluation_id": a.evaluation_id, "date": a.evaluation.date, "report": a.evaluation.kind,
        "branch": _branch(a.evaluation.branch), "approval_status": a.evaluation.status_label,
        "item": a.line.item_name, "section": a.line.section, "rating": a.line.rating, "out_of": a.line.out_of,
        "note": a.line.note, **action_json(a, photo_ref)} for a in rows]}


def action_photo_for(bqs, pk, user=None):
    from ..models import ActionPhoto
    p = ActionPhoto.objects.filter(pk=pk, action__evaluation__in=_reports(bqs, user)).first()
    if not p or not p.image:
        raise ApiError(404, f"action photo {pk} not found")
    return p
