"""Each step of the cycle: after saving, approve / reject, write / send the action, operations' review, reject /
accept the action, close."""
from django.utils import timezone

from .capa_items import (
    _dispute_detail,
    _set,
    problem_lines,
    recurring_lines,
    summary,
    sync_actions,
)
from .deadlines import add_hours, policy
from .people import (
    approvers,
    capa_writers,
    may_approve,
    may_ops_review,
    ops_reviewers,
    user_label,
)
from .telling import _log, alert, capa_url, name, notify, resolve, route, tell, url, what

# ---------- steps ----------

def after_save(e, user, created, previous):
    """Called after the entry form saved a quality visit. `previous` = its status before the save."""
    pol = policy(e.kind)
    if not pol.enabled:
        return
    now = timezone.now()
    if created or previous in ("", "returned"):
        if not pol.visit_approval or may_approve(user, e):
            if not created:
                _log(e, user, "resubmitted")
            # saved by a quality manager (or with visit approval switched off): approved with the save itself
            approve(e, user if pol.visit_approval else None, auto=False, pol=pol, direct=created or not pol.visit_approval,
                    actor=user)
            return
        _set(e, status="pending", stage_at=now, deadline=add_hours(now, pol.approve_hours, pol), overdue_sent=False)
        if created:
            code, text = "submitted", alert("submitted", الزيارة=name(e), الاسم=user_label(user))
        else:
            _log(e, user, "resubmitted")
            code, text = "resubmitted", alert("resubmitted", الزيارة=name(e), الاسم=user_label(user))
        tell(e, code, text, url(e), pol, skip=user, also=approvers(e.branch, pol, e))
        return
    if e.locked:
        sync_actions(e)
        owned.sync(e, pol)
        if e.status == "capa" and not e.actions.exists():
            close(e, user, pol=pol)


def approve(e, user, auto=False, pol=None, direct=False, actor=None):
    """Visit approved (by `user`, automatically, or straight away when visit approval is switched off):
    it goes to the branch manager for the corrective action, or closes when there's nothing to correct."""
    pol = pol or policy(e.kind)
    actor = actor or user
    now = timezone.now()
    e.approved_by, e.approved_at, e.auto_approved = (None if auto else user), now, auto
    e.return_reason = ""
    e.save(update_fields=["approved_by", "approved_at", "auto_approved", "return_reason"])
    if not direct:
        _log(e, None if auto else user, "auto_approved" if auto else "approved")
    head = "اتعمدت تلقائياً" if auto else "اتعمدت"
    copies = resolve(e, route(pol, "approved"), pol)
    if pol.capa and problem_lines(e):
        _set(e, status="capa", stage_at=now, deadline=add_hours(now, pol.capa_hours, pol), escalation=0,
             overdue_sent=False, capa_rejects=0, capa_reminded=False)
        sync_actions(e)
        writers = capa_writers(e.branch, pol, e)
        notify(writers, alert("capa_asked", التقرير=what(e), الاعتماد=head, الساعات=pol.capa_hours,
                              الملخص=summary(e)), capa_url(e), skip=actor)
        writer_ids = {u.pk for u in writers}
        notify([u for u in copies if u.pk not in writer_ids],
               alert("approved", التقرير=what(e), الاعتماد=head, الملخص=summary(e)), url(e), skip=actor)
        rec = recurring_lines(e)
        if rec:
            items = "، ".join(l.item.label if l.item else l.item_name for l in rec[:5])
            tell(e, "recurring", alert("recurring", الزيارة=name(e), البنود=items), capa_url(e), pol, skip=actor)
    else:
        notify(copies, alert("approved", التقرير=what(e), الاعتماد=head, الملخص=summary(e)), url(e), skip=actor)
    if auto:
        tell(e, "auto_approved", alert("auto_approved", الساعات=pol.approve_hours, الزيارة=name(e)), url(e), pol)
    if e.status != "capa":
        close(e, None if auto else user, pol=pol, quiet=True)
    # the problems in items another department answers for go to it (quality/owned/)
    owned.sync(e, pol)
    # a newer visit settles the corrective actions still waited for in an older one (and the other way round)
    settle_older(e, actor)
    if e.status == "capa":
        settle_from_newer(e, actor)


def reject_visit(e, user, reason, pol=None):
    pol = pol or policy(e.kind)
    now = timezone.now()
    _set(e, status="returned", return_reason=reason, returns=e.returns + 1, stage_at=now,
         deadline=add_hours(now, pol.fix_hours, pol), overdue_sent=False)
    _log(e, user, "returned", reason)
    tell(e, "returned", alert("returned", الساعات=pol.fix_hours, الزيارة=name(e), السبب=reason), url(e), pol,
         skip=user, also=[e.created_by])


    # even after an automatic approval the branch side isn't told: the visit is just hidden from it again until it's
    # approved, and then they hear about it as usual


def _in_short(a):
    """What the branch answered for one item, in a few words, for the alert."""
    if a.mode == "dept" and a.picked_dept:
        return f"تبع {a.picked_dept.name}"
    return a.preventive[:60]


def submit_capa(e, user, pol=None, on_time_out=False):
    """The corrective action goes to its review. `on_time_out`: the last deadline sent the finished items by itself
    (ready_items.py); `user` is then whoever wrote them."""
    pol = pol or policy(e.kind)
    now = timezone.now()
    first = e.status == "capa"
    for a in e.actions.select_related("cause_type").prefetch_related("photos"):
        if a.review == "rejected":
            a.review = ""
        a.drop_unused()
        a.save(update_fields=["review", "cause", "immediate", "preventive", "root_cause", "cause_type", "picked_dept",
                              "dept_reason"])
        if not a.settled:
            mark_sent(a, pol, now)
    actions = list(e.actions.select_related("line", "picked_dept"))
    disputes = [a for a in actions if a.dispute == "open"]
    now_ = timezone.now()
    for a in disputes:
        if not a.dispute_at:
            a.dispute_by, a.dispute_at = user, now_
            a.save(update_fields=["dispute_by", "dispute_at"])
    _log(e, None if on_time_out else user,
         "capa_partial" if on_time_out else "capa_submitted" if first else "capa_resubmitted",
         extra=[_dispute_detail(a, "filed", a.dispute_reason) for a in disputes])
    todo = [a for a in actions if a.dispute != "open" and not a.settled]   # the actions written this time
    short = " | ".join(f"{a.line.item_name[:40]}: {_in_short(a)}" for a in todo[:2])
    objected = f" · ⚖ {len(disputes)} اعتراض على التقييم" if disputes else ""
    # a dispute always needs someone to answer it, even when reviewing the actions is switched off
    review = pol.capa_review or bool(disputes)
    reviewers = approvers(e.branch, pol, e) if review else []
    # operations approve the actions first (disputes are the approver's alone); skipped when there's no action to
    # approve, nobody to approve it, or the writer could approve it themselves (a manager who stepped in)
    ops = (ops_reviewers(e, pol) if pol.ops_review and todo
           and not (user and may_ops_review(user, e)) else [])
    told = {u.pk for u in reviewers + ops}
    copies = [u for u in resolve(e, route(pol, "capa_submitted"), pol) if u.pk not in told]
    notify(copies, alert("capa_submitted", الزيارة=name(e), العدد=len(todo) + len(disputes), الاعتراضات=objected, المختصر=short),
           capa_url(e), skip=user)
    _set(e, capa_submitted_at=now)
    # items whose cause is another department's go to it (causes/routing.py)
    from ..causes import route_items
    route_items(e, pol)
    if ops:
        _set(e, status="capa_ops", stage_at=now, deadline=add_hours(now, pol.ops_hours, pol), overdue_sent=False)
        notify(ops, alert("capa_ops", الساعات=pol.ops_hours, الزيارة=name(e), الاعتراضات=objected), capa_url(e),
               skip=user)
        return
    to_review(e, user, pol)


def to_review(e, user, pol=None, head=""):
    """The corrective action goes to the approver's review, or the visit closes when there's none to do."""
    pol = pol or policy(e.kind)
    disputes = e.actions.filter(dispute="open").count()
    if not (pol.capa_review or disputes):
        close(e, None, pol=pol)
        return
    now = timezone.now()
    objected = f" · ⚖ {disputes} اعتراض على التقييم" if disputes else ""
    _set(e, status="capa_review", stage_at=now, deadline=add_hours(now, pol.review_hours, pol), overdue_sent=False)
    notify(approvers(e.branch, pol, e),
           alert("capa_review", قبلها=head, الساعات=pol.review_hours, الزيارة=name(e), الاعتراضات=objected),
           capa_url(e), skip=user)


def ops_decide(e, user, bad, pol=None):
    """Operations' answer on the corrective action: send back the items in `bad` ({action id: reason}) to the
    branch manager (it counts as a rejection), or approve it on to the approver."""
    pol = pol or policy(e.kind)
    if bad:
        reject_capa(e, user, bad, pol=pol, by="التشغيل")
        return "returned"
    _log(e, user, "ops_approved")
    to_review(e, user, pol, head=f"التشغيل ({user_label(user)}) اعتمد الإجراء — ")
    return e.status


def reject_capa(e, user, reasons, pol=None, count=True, by="", keep=False):
    """`reasons`: {action id: reason} for the rejected items (at least one). `count`=False when only disputes
    send it back: that isn't a rejected action, so it doesn't count towards the escalation after N rejections.
    `keep`: leave the other items' review as it is (operations rejected an objection: nobody reviewed them yet)."""
    pol = pol or policy(e.kind)
    now = timezone.now()
    for a in e.actions.all():
        if a.pk in reasons:   # the branch sends it again (and its photo with it, unless its fix date is still to come)
            a.review, a.review_note = "rejected", reasons[a.pk]
            a.sent_at, a.photo_owed, a.photo_asked = None, False, False
        elif keep or a.dispute == "open" or a.superseded or a.unanswered:   # waits for the approver, or needs no review
            continue
        else:   # operations sending items back isn't the approver's review of the others
            a.review, a.review_note = a.review if by else "accepted", ""
        a.save(update_fields=["review", "review_note", "sent_at", "photo_owed", "photo_asked"])
    rejects = e.capa_rejects + (1 if count else 0)
    _set(e, status="capa_returned", capa_rejects=rejects, stage_at=now,
         deadline=add_hours(now, pol.capa_fix_hours, pol), overdue_sent=False, capa_reminded=False)
    text = " | ".join(reasons.values())
    _log(e, user, ("ops_rejected" if by else "capa_rejected") if count else "capa_back_disputes", text)
    head = (f"الإجراء التصحيحي اترفض{f' من {by}' if by else ''} ({rejects})" if count
            else "الرد على الاعتراض وصل ومطلوب إجراء تصحيحي")
    tell(e, "capa_rejected",
         alert("capa_rejected", العنوان=head, الزيارة=name(e), الساعات=pol.capa_fix_hours, الأسباب=text),
         capa_url(e), pol, skip=user, also=capa_writers(e.branch, pol, e))
    steps = len(pol.steps())
    if count and pol.sector_rejects and rejects >= pol.sector_rejects and e.escalation < max(steps, 1):
        _set(e, escalation=max(steps, 1))
        notify(resolve(e, route(pol, "rejects_escalation"), pol),
               alert("rejects_escalation", العدد=rejects, الزيارة=name(e)), capa_url(e))


def accept_capa(e, user, auto=False, pol=None):
    pol = pol or policy(e.kind)
    for a in e.actions.filter(unanswered=False):
        a.review, a.review_note = "accepted", ""
        a.save(update_fields=["review", "review_note"])
    _set(e, capa_auto=auto)
    _log(e, None if auto else user, "capa_auto" if auto else "capa_accepted")
    if auto:
        tell(e, "capa_auto", alert("capa_auto", الساعات=pol.review_hours, الزيارة=name(e)), url(e), pol)
    close(e, None if auto else user, pol=pol)


def close(e, user, pol=None, quiet=False):
    pol = pol or policy(e.kind)
    now = timezone.now()
    _set(e, status="closed", closed_at=now, deadline=None, stage_at=now)
    # items the branch put on another department go to it now that they are accepted (causes/routing.py)
    from ..causes import route_accepted
    route_accepted(e, pol)
    if not quiet:
        tell(e, "closed", alert("closed", التقرير=what(e), الزيارة=name(e)), url(e), pol, skip=user)


# imported last: newer_visit.py and ready_items.py use the steps above, and owned/ uses the workflow package
from .. import owned  # noqa: E402
from .newer_visit import settle_from_newer, settle_older  # noqa: E402
from .ready_items import mark_sent  # noqa: E402
