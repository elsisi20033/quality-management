"""Charging a compensation to the delivery employee («موظف الدليفري»), on the recording form and on the complaint's page:
the names to pick from in each branch, and checking what was typed (his name, the reason, and who in delivery
asked). It isn't counted in the compensation paid (models: company_paid)."""
from django.contrib.auth import get_user_model

from ..models import Complaint, ComplaintResponsible
from ..permissions import DEPT_PREFIX, allowed_ids, can, expand_jobs, role_name, role_of
from .drivers import one_spelling
from .telling import full_name


def department_people(flag):
    """Everyone in the departments of the responsibles ticked `flag`: «asks_driver» = delivery (الطيار، مشرف توصيل),
    «asks_agent» = the call centre."""
    departments = ComplaintResponsible.objects.filter(**{flag: True}, department__isnull=False)
    jobs = expand_jobs([f"{DEPT_PREFIX}{pk}" for pk in departments.values_list("department_id", flat=True).distinct()])
    people = (get_user_model().objects.filter(is_active=True, profile__role__in=jobs).select_related("profile")
              .prefetch_related("profile__branches"))
    return [u for u in people if can(u, "complaint.view")]


def by_job(people):
    """These people's names under their job, for a list with titles: [(job, [names])], in the order of `people`."""
    groups = {}
    for u in people:
        groups.setdefault(role_name(role_of(u)), []).append(full_name(u))
    return [(job, sorted(set(names))) for job, names in groups.items()]


def names_in(groups):
    return [n for _, names in groups for n in names]


def lists(branches):
    """{branch id: {"askers": who may have asked, "drivers": the delivery employees known there}}. The employees have no
    accounts: their names come from the branch's complaints. The askers, by job: the branch's delivery supervisors,
    then the area manager and the department's manager (who see it without a branch of their own)."""
    people = department_people("asks_driver")
    own_branches = {u.pk: {x.pk for x in u.profile.branches.all()} for u in people}
    typed = {}
    for branch, name in (Complaint.objects.filter(branch__in=branches).exclude(driver="").order_by()
                         .values_list("branch_id", "driver")):
        typed.setdefault(branch, []).append(name)
    out = {}
    for b in branches:
        # whose own branches (chosen on their user page) have this one, even when their job sees every branch
        own = [u for u in people if b.pk in own_branches[u.pk]]
        managers = [u for u in people if not own_branches[u.pk] and b.pk in allowed_ids(u)]
        out[b.pk] = {"askers": by_job(own + managers),
                     "drivers": one_spelling(typed.get(b.pk, []))}
    return out


def typed(P, branch, saved_asker=""):
    """The employee's details from the form `P`: ({field of the complaint: value}, [(input, what is wrong)]).
    `saved_asker`: the one saved earlier, still allowed when the list has changed since."""
    text = lambda name, most: " ".join(P.get(name, "").split())[:most]
    details = {"charge_driver": text("charge_driver", 120), "charge_reason": text("driver_reason", 200),
               "charge_asked_by": P.get("driver_asked_by", "").strip()}
    wrong = []
    if not details["charge_driver"]:
        wrong.append(("charge_driver", "اختار موظف الدليفري اللي هيتحمّل التعويض."))
    if not details["charge_reason"]:
        wrong.append(("driver_reason", "اكتب سبب التحميل على الموظف."))
    if details["charge_asked_by"] not in {*names_in(lists([branch])[branch.pk]["askers"]), saved_asker} - {""}:
        wrong.append(("driver_asked_by", "اختار مين من الدليفري طلب التحميل من القايمة."))
    return details, wrong
