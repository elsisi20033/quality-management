"""Deadlines, run at most once a minute: approve / accept automatically when the time runs out, remind, escalate,
close a report whose corrective action never came, and tell a department that is late answering an item."""
import time

from django.db import transaction
from django.utils import timezone

from .capa_items import _set
from .deadlines import add_hours, hours_between, policy, time_left_label
from .people import approvers, capa_writers, ops_reviewers
from .ready_items import ask_owed_photos, finish_with_ready
from .steps import accept_capa, approve, close, to_review
from .telling import _log, alert, capa_url, name, notify, resolve, tell, url, what
from .unsent import tell_unsent

# ---------- deadlines ----------

def sweep(now=None):
    """Apply passed deadlines and send escalations. Returns how many visits it acted on."""
    from ..models import Evaluation, report_types
    pols = {kind: policy(kind) for kind in report_types()}
    now = now or timezone.now()
    done = 0
    # every open report, also of a report whose approval was switched off since: it finishes its cycle
    qs = Evaluation.objects.filter(status__in=("pending", "returned", "capa", "capa_ops", "capa_review",
                                               "capa_returned")).select_related("branch", "created_by")
    for e in qs:
        with transaction.atomic():
            # lock the row so two processes don't act on the same visit
            e = Evaluation.objects.select_for_update(of=("self",)).select_related("branch", "created_by").get(pk=e.pk)
            if _sweep_one(e, pols.get(e.kind) or policy(e.kind), now):
                done += 1
    # items sent to a department whose time ran out (causes/routing.py)
    from .. import owned
    from ..causes import sweep_departments
    return done + sweep_departments(now) + owned.sweep(now) + ask_owed_photos(now)


def _sweep_one(e, pol, now):
    late = e.deadline is not None and e.deadline <= now
    if e.status == "pending" and late:
        if pol.auto_approve:
            approve(e, None, auto=True, pol=pol)
            return True
        if not e.overdue_sent:
            _set(e, overdue_sent=True)
            tell(e, "overdue_approve", alert("overdue_approve", الزيارة=name(e)), url(e), pol,
                 also=approvers(e.branch, pol, e))
            return True
    elif e.status == "returned" and late and not e.overdue_sent:
        _set(e, overdue_sent=True)
        tell(e, "overdue_fix", alert("overdue_fix", الساعات=pol.fix_hours, الزيارة=name(e)), url(e), pol,
             also=[e.created_by])
        return True
    elif e.status == "capa_ops" and late:
        if pol.ops_auto_pass:
            _log(e, None, "ops_auto")
            notify(ops_reviewers(e, pol), alert("ops_passed", المعتمد=e.approver_title, الزيارة=name(e)),
                   capa_url(e))
            to_review(e, None, pol, head="عدّى من التشغيل تلقائياً (المدة خلصت) — ")
            return True
        if not e.overdue_sent:
            _set(e, overdue_sent=True)
            tell(e, "overdue_ops", alert("overdue_ops", الزيارة=name(e)), capa_url(e), pol,
                 also=ops_reviewers(e, pol))
            return True
    elif e.status == "capa_review" and late:
        # a dispute needs a person's answer: never accepted automatically
        if pol.auto_accept and not e.actions.filter(dispute="open").exists():
            accept_capa(e, None, auto=True, pol=pol)
            return True
        if not e.overdue_sent:
            _set(e, overdue_sent=True)
            tell(e, "overdue_review", alert("overdue_review", الزيارة=name(e)), capa_url(e), pol,
                 also=approvers(e.branch, pol, e))
            return True
    elif e.status in ("capa", "capa_returned"):
        if _close_missed(e, pol, now):
            return True
        reminded = _remind(e, pol, now)
        unsent = tell_unsent(e, pol, now)
        return (bool(e.approved_at) and _escalate(e, pol, now)) or reminded or unsent
    return False


def close_due(e, pol):
    """When a report still waiting for its corrective action closes without one (`capa_close_hours` from the
    approval, or from the rejection of the action); None when that's off."""
    start = e.approved_at if e.status == "capa" else e.stage_at
    if not pol.capa_close_hours or not start:
        return None
    return add_hours(start, pol.capa_close_hours, pol)


def _close_missed(e, pol, now):
    """The last deadline passed and no item of the corrective action is finished: the report closes with its items as they
    are, counts as approved, and is counted against the branch manager (`capa_missed`)."""
    due = close_due(e, pol)
    if not due or due > now:
        return False
    if finish_with_ready(e, pol):   # some items were finished: they go to the review
        return True
    returned = e.status == "capa_returned"
    _set(e, capa_missed=True)
    _log(e, None, "capa_missed")
    close(e, None, pol=pol, quiet=True)
    why = "ماتعدّلش الإجراء التصحيحي المرفوض" if returned else "ماتبعتش إجراء تصحيحي"
    tell(e, "capa_missed", alert("capa_missed", التقرير=what(e), السبب=why, الساعات=pol.capa_close_hours,
                                 الزيارة=name(e)), url(e), pol, also=capa_writers(e.branch, pol, e))
    # a branch that keeps closing visits like this is escalated (causes/habit.py)
    from ..causes import check_habit
    check_habit(e, pol)
    return True


def _remind(e, pol, now):
    """Once per corrective action deadline, `capa_remind_hours` before it: the branch manager is reminded (on the
    phone) what is still missing. Not when the whole step is shorter than that (it would come right away)."""
    hours = pol.capa_remind_hours
    if not hours or e.capa_reminded or not e.deadline or not e.stage_at:
        return False
    left = hours_between(now, e.deadline, pol)
    if not 0 < left <= hours or hours_between(e.stage_at, e.deadline, pol) <= hours:
        return False
    _set(e, capa_reminded=True)
    actions = [a for a in e.actions.select_related("line") if not a.settled]
    todo = sum(1 for a in actions if (e.status == "capa_returned" and a.review == "rejected")
               or (e.status == "capa" and a.missing(pol.asks_photo(a))))
    still = f" — لسه {todo} من {len(actions)} بند" if todo else " — جاهز، دوس «إرسال»"
    notify(capa_writers(e.branch, pol, e),
           alert("capa_due_soon", الباقي=time_left_label(e.deadline, now), الزيارة=name(e), لسه=still), capa_url(e))
    return True


def _escalate(e, pol, now):
    """Escalation steps from «إعدادات الاعتماد», counted from the approval: only the latest step that is due is sent
    (each once). The branch manager gets it as a reminder, everyone else as an escalation (a copy on the first)."""
    steps = pol.steps()
    waited = hours_between(e.approved_at, now, pol)
    due = [i for i, st in enumerate(steps) if waited >= st["hours"]]
    if not due or due[-1] < e.escalation:
        return False
    i = due[-1]
    st = steps[i]
    _set(e, escalation=i + 1)
    people = resolve(e, st.get("to", []), pol)
    writers = {u.pk for u in capa_writers(e.branch, pol, e)}
    late = f"{st['hours']} ساعة من غير إجراء تصحيحي"
    sent = e.actions.filter(sent_at__isnull=False).count()
    if sent:   # item by item: some of it came
        late = f"{st['hours']} ساعة واتبعت {sent} بند من {e.actions.count()}"
    notify([u for u in people if u.pk in writers], alert("capa_late", الزيارة=name(e), التأخير=late), capa_url(e))
    others = [u for u in people if u.pk not in writers]
    if i == 0 and len(others) < len(people):
        notify(others, alert("capa_late_copy", الزيارة=name(e), الساعات=st["hours"]), capa_url(e))
    else:
        notify(others, alert("capa_escalation", التأخير=late, الزيارة=name(e)), capa_url(e))
    return True


_last = {"at": 0.0}


def sweep_soon():
    """Run `sweep()` at most once a minute per process (from the presence middleware)."""
    if time.monotonic() - _last["at"] < 60:
        return
    _last["at"] = time.monotonic()
    try:
        sweep()
    except Exception:   # never break a page because of the deadlines; the next minute tries again
        import logging
        logging.getLogger("quality.workflow").exception("approval sweep failed")
