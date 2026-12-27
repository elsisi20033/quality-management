"""Charging a compensation to the delivery employee («موظف الدليفري»), on the recording form and on the complaint's page:
the names to pick from in each branch, and checking what was typed (his name, the reason, and which delivery supervisor of
the branch asked). It isn't counted in the compensation paid (models: company_paid)."""
from django.contrib.auth import get_user_model

from ..models import Complaint, ComplaintResponsible
from ..permissions import DEPT_PREFIX, allowed_ids, can, expand_jobs
from .drivers import one_spelling
from .telling import full_name


def _delivery_people():
    """Everyone in the departments of the responsibles who are asked for a driver's name (الطيار، مشرف توصيل)."""
    departments = ComplaintResponsible.objects.filter(asks_driver=True, department__isnull=False)
    jobs = expand_jobs([f"{DEPT_PREFIX}{pk}" for pk in departments.values_list("department_id", flat=True).distinct()])
    people = (get_user_model().objects.filter(is_active=True, profile__role__in=jobs).select_related("profile")
              .prefetch_related("profile__branches"))
    return [u for u in people if can(u, "complaint.view")]


def lists(branches):
    """{branch id: {"askers": its delivery supervisors, "drivers": the delivery employees known there}}. The employees
    have no accounts: their names come from the branch's complaints. A branch with no supervisor of its own gets the
    delivery managers who see it."""
    people = _delivery_people()
    typed = {}
    for branch, name in (Complaint.objects.filter(branch__in=branches).exclude(driver="").order_by()
                         .values_list("branch_id", "driver")):
        typed.setdefault(branch, []).append(name)
    out = {}
    for b in branches:
        # whose own branches (chosen on their user page) have this one, even when their job sees every branch
        own = [u for u in people if b.pk in {x.pk for x in u.profile.branches.all()}]
        askers = own or [u for u in people if b.pk in allowed_ids(u)]
        out[b.pk] = {"askers": sorted({full_name(u) for u in askers}), "drivers": one_spelling(typed.get(b.pk, []))}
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
    if details["charge_asked_by"] not in {*lists([branch])[branch.pk]["askers"], saved_asker} - {""}:
        wrong.append(("driver_asked_by", "اختار مشرف الدليفري اللي طلب التحميل من القايمة."))
    return details, wrong
