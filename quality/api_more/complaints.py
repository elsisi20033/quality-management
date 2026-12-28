"""Customer complaints for the API: the list with its counts, one complaint, its photos (and its videos' details)
and the complaint lists."""
from django.db.models import Q

from ..api import ApiError, _as_int, _branch, _user
from ..permissions import can
from .clean import field_rows
from .common import _need, _page, _range

# ---------------------------------------------------------------- customer complaints

def _complaints(user):
    """The complaints `user` may open (their branches, and the ones they recorded); None = all of them."""
    from ..complaints import scoped
    from ..models import Complaint
    if user is None:
        return Complaint.objects.select_related("branch", "created_by").prefetch_related("dept_actions__department")
    _need(user, "complaint.view", "complaint.edit", "complaint_safety.edit")
    return scoped(user)


def _who(user):
    """May `user` see the names of who recorded / edited a complaint? (None = the server itself.)"""
    return user is None or can(user, "complaint_who.view")


def _sees_phone(user):
    """May `user` see the customer's number? Else it is stars (complaints/phone.py)."""
    from ..complaints.phone import sees_phone
    return sees_phone(user)


def _complaint_json(c, photo_ref=None, who=True, show_phone=True):
    from ..complaints.phone import shown
    key, label = c.stage
    out = {"id": c.pk, "date": c.date, "branch": _branch(c.branch), "customer": c.customer,
           "phone": shown(c.phone, show_phone),
           "channel": c.channel, "order_no": c.order_no, "order_time": c.order_time,
           "complaint_time": c.complaint_time, "type": c.type, "cause": c.cause, "responsible": c.responsible,
           "all_causes": c.all_causes, "all_responsibles": c.all_responsibles,
           "department": c.department, "driver": c.driver, "details": c.details, "action": c.action,
           "customer_reply": c.reply, "compensated": c.compensated, "compensation_type": c.comp_type,
           "compensation_cost": c.comp_cost, "documented": c.documented, "notes": c.notes,
           "stage": key, "stage_label": label, "final_status": c.final_status, "ops_rating": c.ops_rating,
           "review_note": c.review_note, "reviewed_by": _user(c.reviewed_by), "reviewed_at": c.reviewed_at,
           "feedback": c.feedback, "feedback_note": c.feedback_note, "feedback_at": c.feedback_at, "corrective_action_required": c.capa_required,
           "branch_cause": c.capa_cause, "branch_action": c.capa_action, "branch_action_by": _user(c.capa_by),
           "branch_action_at": c.capa_at,
           "verified": {"yes": True, "no": False}.get(c.verified), "warning": c.warning, "charged_to": c.charge_to,
           "charged_to_label": c.charge_label, "charged_branch": c.charge_branch, "charged_driver": c.charge_driver,
           "charged_agent": c.charge_agent, "charged_agent_code": c.charge_agent_code,
           "charge_reason": c.charge_reason, "charge_asked_by": c.charge_asked_by, "food_safety": c.safety,
           "food_safety_by": _user(c.safety_by), "food_safety_action": c.safety_action,
           "food_safety_problem_open": c.safety_open, "food_safety_note": c.safety_note,
           "root_cause_required": c.root_required, "root_cause": c.root_cause, "root_cause_note": c.root_note, "root_cause_at": c.root_at,
           # the departments the call centre put it on, and what each wrote (action "" = still waiting, only when
           # department_action_required; when it isn't, what was written before is cancelled and left out)
           "department_action_required": c.dept_action_required,
           "department_actions": [{"department": a.department.name, "asked_at": a.asked_at, "note": a.note,
                                   **({"cause": a.cause, "action": a.action, "written_at": a.written_at}
                                      if c.dept_action_required else {"cause": "", "action": "", "written_at": None})}
                                  for a in c.dept_actions.all()],
           "imported_from_sheet": c.imported, "created_at": c.created_at}
    if who:   # who recorded it and who did the feedback: «complaint_who.view» (the call centre and delivery)
        out["created_by"], out["feedback_by"] = _user(c.created_by), _user(c.feedback_by)
    if photo_ref:
        out["photos"] = [photo_ref(p) for p in c.photos.all()]
        # videos are watched in the app (not sent through the API): what kind, how big, when
        out["videos"] = [{"kind": v.kind, "size_mb": v.size_mb, "uploaded_at": v.created_at} for v in c.videos.all()]
    return out


def data_complaints(bqs, branch=None, date_from=None, date_to=None, type=None, stage=None, department=None,
                    phone=None, q=None, limit=100, offset=0, user=None):
    """Customer complaints (newest first) and, for the same filter, how many per stage, branch, problem type,
    cause and responsible, the compensation paid and the customers who complained more than once."""
    from django.db.models import Count

    from ..models import company_paid

    from ..complaints import STAGES, _count_names, _count_rows, _stage_q, driver_rows
    from ..complaints import phone as phones
    show_phone = _sees_phone(user)
    qs = _complaints(user).prefetch_related("photos")
    if (b := _as_int(branch, "branch")) is not None:
        qs = qs.filter(branch_id=b)
    d_from, d_to = _range(date_from, date_to, days=None if date_from or date_to else 30)
    if d_from:
        qs = qs.filter(date__gte=d_from)
    if d_to:
        qs = qs.filter(date__lte=d_to)
    if type:
        qs = qs.filter(type=type)
    if department:
        qs = qs.filter(department=department)
    if stage:
        if stage not in dict(STAGES):
            raise ApiError(400, "'stage' must be one of: " + ", ".join(dict(STAGES)))
        qs = qs.filter(_stage_q(stage))
    if phone:   # part of a number only for whoever sees numbers; the others give the whole number
        by_phone = phones.search_q(phone, show_phone)
        qs = qs.filter(by_phone) if by_phone is not None else qs.none()
    if q:
        qs = qs.filter(Q(details__icontains=q) | Q(customer__icontains=q) | Q(notes__icontains=q))
    count = lambda field: [{"name": r[field] or "—", "count": r["n"], "compensation": r["cost"] or 0}
                           for r in qs.values(field).annotate(n=Count("id"), cost=company_paid()).order_by("-n")]
    # a complaint with more than one cause / responsible counts once for each
    names = lambda field, extra: [{"name": r["name"], "count": r["n"], "compensation": r["cost"]}
                                  for r in _count_names(qs, field, extra)]
    limit, offset, page = _page(qs, limit, offset)
    return {
        "count": qs.count(), "limit": limit, "offset": offset, "from": d_from, "to": d_to,
        "compensation_total": qs.aggregate(s=company_paid())["s"] or 0,
        "by_stage": [{"stage": k, "label": label, "count": qs.filter(_stage_q(k)).count()} for k, label in STAGES],
        "by_branch": count("branch__name"), "by_type": count("type"), "by_cause": names("cause", "extra_causes"),
        "by_responsible": names("responsible", "extra_responsibles"), "by_department": count("department"),
        "by_root_cause": [{"name": r["name"], "count": r["n"], "compensation": r["cost"]}
                          for r in _count_rows(qs.exclude(root_cause=""), "root_cause")],
        "by_driver": [{"name": r["name"], "count": r["n"], "compensation": r["cost"]} for r in driver_rows(qs, 50)],
        "repeat_customers": [{"phone": r["phone"], "complaints": r["n"], "last_complaint_id": r["ref"]}
                             for r in phones.repeat_customers(qs, 20, show_phone)],
        "results": [_complaint_json(c, who=_who(user), show_phone=show_phone) for c in page],
    }


def data_complaint(bqs, pk, photo_ref, user=None):
    """One complaint in full, with its WhatsApp message, photos and the same customer's earlier complaints."""
    from ..complaints import timeline, whatsapp
    c = _complaints(user).prefetch_related("photos", "videos").filter(pk=pk).first()
    if not c:
        raise ApiError(404, f"complaint {pk} not found")
    others = _complaints(user).filter(phone=c.phone).exclude(pk=c.pk).order_by("-date", "-id")[:20]
    show_phone = _sees_phone(user)
    who = _who(user)
    return {**_complaint_json(c, photo_ref, who=who, show_phone=show_phone),
            # the complaint's log, with the names only for «complaint_who.view», as on its page
            "log": [{"at": v.at, "text": v.text, **({"by": _user(v.user)} if who else {})}
                    for v in c.events.select_related("user")[:50]],
            # what the departments it went to answered (e.g. delivery)
            "department_replies": [{"department": r.department.name, "text": r.text, "by": _user(r.by), "at": r.at}
                                   for r in c.dept_replies.filter(side="dept").select_related("department", "by")],
            # «المتابعات»: the departments, the call centre, the branch and the calls to the customer, oldest first
            "updates": [{"from": x["author"], "kind": x["kind"], "to": x.get("to", ""), "text": x["text"],
                         "cause": x.get("cause", ""), "call_result": x.get("result", ""), "at": x["at"],
                         **({"by": _user(x["by"])} if x["by"] else {})} for x in timeline(c, who)],
            "whatsapp_message": whatsapp(c, show_phone=show_phone),
            "customer_other_complaints": [{"id": o.pk, "date": o.date, "branch": o.branch.name, "type": o.type,
                                           "cause": o.cause} for o in others]}


def complaint_photo_for(bqs, pk, user=None):
    from ..models import ComplaintPhoto
    p = ComplaintPhoto.objects.filter(pk=pk, complaint__in=_complaints(user)).first()
    if not p or not p.image:
        raise ApiError(404, f"complaint photo {pk} not found")
    return p


def data_complaint_lists(bqs, user=None):
    """The lists of the complaint screen, as kept in «إعدادات الشكاوى»: problem types with their causes and allowed
    responsibles, responsibles with their department, departments with the jobs they notify, and the simple lists
    (order channels, actions, customer replies, compensation types, final statuses, feedback results, root causes)."""
    from ..complaints import job_choices, receiving_departments
    from ..models import (
        COMPLAINT_OPTION_FLAGS,
        COMPLAINT_OPTION_KINDS,
        ComplaintOption,
        ComplaintResponsible,
        ComplaintTimeSettings,
        ComplaintType,
    )
    _need(user, "complaint_data.view", "complaint.view", "complaint.edit")
    jobs = dict(job_choices())
    times = ComplaintTimeSettings.get() if user is None or can(user, "complaint_data.view") else None
    return {
        "types": [{"id": t.pk, "name": t.name, "active": t.active, "asks_branch_corrective_action": t.opens_capa,
                   "asks_department_corrective_action": t.asks_dept_action,
                   "goes_to_quality_supervisors": t.safety_pool, "root_cause_required": t.needs_root, "note_for_call_centre": t.staff_note, "max_causes": t.max_causes,
                   "max_responsibles": t.max_responsibles, "linked_items": [i.label for i in t.items.all()],
                   "causes": [{"id": x.pk, "name": x.name, "active": x.active} for x in t.causes.all()],
                   "responsibles": [r.name for r in t.responsibles.all()]}
                  for t in ComplaintType.objects.prefetch_related("causes", "responsibles", "items")],
        "responsibles": [{"id": r.pk, "name": r.name, "active": r.active, "asks_driver": r.asks_driver,
                          "asks_call_centre_employee": r.asks_agent,
                          "department": r.department.name if r.department else None}
                         for r in ComplaintResponsible.objects.select_related("department")],
        "departments": [{"id": d.pk, "name": d.name, "active": d.active, "may_reply": d.replies_complaints,
                         "notified_jobs": [jobs.get(code, code) for code in d.complaint_roles or []]}
                        for d in receiving_departments()],
        "lists": {kind: {"label": label, "flag": COMPLAINT_OPTION_FLAGS.get(kind),
                         "items": [{"id": o.pk, "name": o.name, "active": o.active,
                                    **({"flag": o.flag} if kind in COMPLAINT_OPTION_FLAGS else {}),
                                    **({"order_number_required": o.needs_order_no} if kind == "channel" else {})}
                                   for o in ComplaintOption.objects.filter(kind=kind)]}
                  for kind, label in COMPLAINT_OPTION_KINDS},
        "time_analysis": field_rows(times, ("basis", "day_start", "band_hours", "daily_up_to", "repeat_times")) if times else None,
    }
