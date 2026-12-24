"""Who approves, who writes the corrective action, who follows a branch, substitutes («البديل»), and who may do which
step of a report."""
from django.contrib.auth import get_user_model
from django.db.models import Q
from django.utils import timezone

from ..page_memo import once
from ..permissions import (
    ancestors,
    branch_allowed,
    can,
    department_family,
    own_ids,
    report_cap,
    role_caps,
    role_of,
    roles,
)
from .deadlines import hours_between, policy, time_left_label

# ---------- who ----------

def user_label(user):
    if not user:
        return "النظام"
    name = user.get_full_name() or user.first_name or user.username
    # set by the pages when someone does a step for somebody else (see on_behalf)
    acting = getattr(user, "on_behalf_of", None)
    return f"{name} (نيابة عن {acting})" if acting else name


def _active():
    """Everyone whose account works, with what the questions below need about them."""
    return once("active people", lambda: list(get_user_model().objects.filter(is_active=True).select_related("profile")
                                              .prefetch_related("profile__branches")))


def sees(user, e):
    """`user` may open report `e` (branch visits are seen by their author and the managers above them)."""
    from ..models import Evaluation
    from ..permissions import scope_reports
    if e is None or not e.rtype.by_chain:
        return True
    return scope_reports(user, Evaluation.objects.filter(pk=e.pk)).exists()


def _visit_managers(e):
    """Default approvers of a branch visit: the nearest job above its author's in the chart that has people who
    see it."""
    author = e.created_by
    if not author or not role_of(author):
        return []
    people = _active()
    for anc in ancestors(role_of(author)):
        if anc == "admin":
            break
        here = [u for u in people if role_of(u) == anc and u.pk != author.pk and sees(u, e)]
        if here:
            return here
    return []


def approvers(branch, pol=None, e=None):
    """Who approves the report and reviews the corrective action: whoever has the report's «يعتمد» box and sees
    it (for a branch visit: the author's managers in the chart who have it, else anyone with it who sees it);
    system admins only when there's nobody else."""
    pol = pol or policy(e.kind if e else "quality")
    cap = report_cap(e.kind if e else pol.kind, "approve")
    people = []
    if e is not None and e.rtype.by_chain:
        people = [u for u in _visit_managers(e) if can(u, cap)]
    if not people:
        people = [u for u in _active() if can(u, cap) and branch_allowed(u, branch) and sees(u, e)]
    if people:
        return [u for u in people if role_of(u) != "admin"] or people
    return [u for u in _active() if role_of(u) == "admin"]


def branch_managers(branch, pol=None):
    """Who writes the corrective action: whoever has the report's «إجراء تصحيحي» box, for branches of their own."""
    pol = pol or policy()
    cap = report_cap(pol.kind, "capa")
    return [u for u in _active() if role_of(u) != "admin" and can(u, cap)
            and branch.pk in own_ids(u)]


def capa_writers(branch, pol=None, e=None):
    """Branch managers, or the approvers when the branch has none."""
    return branch_managers(branch, pol) or approvers(branch, pol, e)


def _other_department(job, branch_job):
    """True when both jobs are in a department and not the same one (a job with no department is never «other», and
    neither is one in a department under the same bigger one: الإنتاج under التشغيل)."""
    rs = roles()
    a, b = [department_family(rs[code]) if code in rs else None for code in (job, branch_job)]
    return bool(a and b and a != b)


def followers(branch, pol=None):
    """(operations managers, sector managers) for the branch: the two jobs with people above the branch
    managers' job in the organisation chart who may see this branch (never quality managers or the system admin)."""
    pol = pol or policy()
    bms = branch_managers(branch, pol)
    codes = {role_of(u) for u in bms} or {c for c in roles() if report_cap(pol.kind, "capa") in role_caps(c)}
    people = _active()
    ops, sector = {}, {}
    for code in codes:
        found = []
        for anc in ancestors(code):
            if anc == "admin":
                break
            # a job of another department (الجودة above مدير الفرع) isn't a follower: look past it
            if _other_department(anc, code):
                continue
            # quality managers approve, they aren't followers: look past them
            here = [u for u in people if role_of(u) == anc and not can(u, report_cap(pol.kind, "approve"))
                    and branch_allowed(u, branch)]
            if here:
                found.append(here)
            if len(found) == 2:
                break
        for level, out in zip(found, (ops, sector)):
            out.update({u.pk: u for u in level})
    return list(ops.values()), [u for pk, u in sector.items() if pk not in ops]


# ---------- substitutes («البديل») and stepping in ----------

def principals(user, day=None):
    """`user`, then whoever they stand in for today (set on the absent person's user page)."""
    if not user or not user.is_authenticated:
        return []
    day = day or timezone.localdate()
    return [user, *once(("absent", user.pk, day), lambda: _absent(user, day))]


def _absent(user, day):
    """Whoever `user` stands in for on `day`."""
    from ..models import Delegation
    return [d.absent for d in Delegation.objects.filter(substitute=user, start__lte=day, end__gte=day,
                                                          absent__is_active=True).select_related("absent")]


def _substitutes(users, day=None):
    """{absent user's id: [who stands in for them today]}."""
    from ..models import Delegation
    day = day or timezone.localdate()
    out = {}
    for d in Delegation.objects.filter(absent__in=[u.pk for u in users], start__lte=day, end__gte=day,
                                       substitute__is_active=True).select_related("substitute"):
        out.setdefault(d.absent_id, []).append(d.substitute)
    return out


def scope_for(user, qs):
    """Reports `user` may open, with those of whoever they stand in for today."""
    from ..permissions import scope_reports
    people = principals(user)
    if len(people) < 2:
        return scope_reports(user, qs)
    ids = set()
    for p in people:
        ids.update(scope_reports(p, qs).values_list("pk", flat=True))
    return qs.filter(pk__in=ids)


def _above(user, people, branch):
    """`user`'s job is above one of `people`'s in the organisation chart, and they see the branch."""
    mine = role_of(user)
    return bool(mine) and branch_allowed(user, branch) and any(mine in ancestors(role_of(p)) for p in people
                                                               if role_of(p))


def _approves(user, evaluation):
    if not sees(user, evaluation):
        return False
    if role_of(user) == "admin":
        return True
    if evaluation.rtype.by_chain:
        return user in approvers(evaluation.branch, policy(evaluation.kind), evaluation)
    return can(user, report_cap(evaluation.kind, "approve")) and branch_allowed(user, evaluation.branch)


def may_approve(user, evaluation):
    if _approves(user, evaluation):
        return True
    # standing in for the approver never lets someone approve their own report, or one they changed themselves
    return user.pk not in (evaluation.created_by_id, evaluation.updated_by_id) and _stands_in(user, evaluation)


def _stands_in(user, evaluation):
    return any(_approves(p, evaluation) for p in principals(user)[1:])


def may_review_capa(user, evaluation):
    """Accepts or rejects the corrective action and the objections. Whoever stands in for the approver can't review
    an action of a branch they write for themselves, or one they wrote or objected in."""
    if _approves(user, evaluation):
        return True
    if not _stands_in(user, evaluation) or _writes_capa(user, evaluation):
        return False
    return not evaluation.actions.filter(Q(updated_by=user) | Q(dispute_by=user)).exists()


def may_review_dept(user, action):
    """Accepts or rejects a department's action (quality/owned/): never the one they sent themselves while standing
    in for the approver."""
    if _approves(user, action.evaluation):
        return True
    return action.sent_by_id != user.pk and _stands_in(user, action.evaluation)


def _writes_capa(user, evaluation):
    if role_of(user) == "admin":
        return True
    pol = policy(evaluation.kind)
    allowed = can(user, report_cap(evaluation.kind, "capa"))
    if allowed and evaluation.branch_id in own_ids(user):
        return True
    return _approves(user, evaluation) and not branch_managers(evaluation.branch, pol)


def may_write_capa(user, evaluation):
    """Writes the corrective action: the branch manager, whoever stands in for them, or (when the settings allow
    it) a manager above the branch manager in the chart."""
    if any(_writes_capa(p, evaluation) for p in principals(user)):
        return True
    pol = policy(evaluation.kind)
    return pol.step_in and _above(user, branch_managers(evaluation.branch, pol), evaluation.branch)


def capa_todo(user):
    """«مطلوب منك النهارده»: the reports whose corrective action this person (or whoever they stand in for) has to
    write, the most urgent first: [{"e", "left", "late", "hours", "todo", "total"}]. Empty for a system admin, and
    for a manager who could only step in."""
    from ..models import Evaluation, report_types
    if not user.is_authenticated or role_of(user) == "admin":
        return []
    people = [p for p in principals(user) if role_of(p) != "admin"]
    if not any(can(p, report_cap(k, "capa")) or can(p, report_cap(k, "approve"))
               for p in people for k in report_types()):
        return []
    qs = (scope_for(user, Evaluation.objects.filter(status__in=("capa", "capa_returned"), deleted_at__isnull=True))
          .select_related("branch").prefetch_related("actions__line", "actions__photos"))
    now = timezone.now()
    out = []
    for e in qs:
        if not any(_writes_capa(p, e) for p in people):
            continue
        pol = policy(e.kind)
        actions = [a for a in e.actions.all() if not a.settled]
        todo = sum(1 for a in actions if (e.status == "capa_returned" and a.review == "rejected")
                   or (e.status == "capa" and a.missing(pol.asks_photo(a))))
        hours = hours_between(now, e.deadline, pol) if e.deadline else None
        out.append({"e": e, "left": time_left_label(e.deadline, now) if e.deadline else "",
                    "late": hours is not None and hours <= 0, "soon": hours is not None and 0 < hours <= 6,
                    "hours": hours, "todo": todo, "total": len(actions)})
    out.sort(key=lambda r: (r["hours"] is None, r["hours"] if r["hours"] is not None else 0))
    return out


def may_dispute(user, evaluation):
    """May object to item ratings: writes the corrective action and has the report's «يعترض على التقييم» box
    (a substitute with the absent branch manager's box; a manager stepping in doesn't object)."""
    return any(_writes_capa(p, evaluation) and (role_of(p) == "admin" or can(p, report_cap(evaluation.kind, "dispute")))
               for p in principals(user))


def may_counter(user, e):
    """May reject the branch manager's objection to a rating («يرفض الاعتراض»: the item was rated right), e.g. the
    operations manager: has the report's «يرفض الاعتراض» box, sees the branch, and an objection was sent and still
    waits for its answer."""
    if e.status not in ("capa_ops", "capa_review") or not e.actions.filter(dispute="open").exists():
        return False
    return any((role_of(p) == "admin" or can(p, report_cap(e.kind, "counter"))) and branch_allowed(p, e.branch)
               for p in principals(user))


def ops_reviewers(e, pol=None):
    """Who approves the corrective action on the operations side before the approver (as set in the settings)."""
    pol = pol or policy(e.kind)
    return resolve(e, pol.ops_reviewers or ["ops"], pol)


def _ops_reviews(user, e, people):
    return role_of(user) == "admin" or user.pk in {u.pk for u in people}


def may_ops_review(user, e):
    pol = policy(e.kind)
    people = ops_reviewers(e, pol)
    if any(_ops_reviews(p, e, people) for p in principals(user)):
        return True
    return pol.step_in and _above(user, people, e.branch)


def on_behalf(user, e, step):
    """Whom `user` does `step` («approve», «capa», «ops») for: None when it's their own; else the absent person's
    name, or the job they step in for."""
    people = ops_reviewers(e) if step == "ops" else None
    own = {"approve": lambda p: _approves(p, e), "capa": lambda p: _writes_capa(p, e),
           "ops": lambda p: _ops_reviews(p, e, people)}[step]
    found = principals(user)
    if not found or own(user):
        return None
    for p in found[1:]:
        if own(p):
            return user_label(p)
    return {"capa": "مدير الفرع", "ops": "التشغيل"}.get(step)


# imported last: these parts use each other, so each loads completely before the other one
from .telling import resolve  # noqa: E402
