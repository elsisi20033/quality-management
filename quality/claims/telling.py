"""Who hears of a claim, and telling them."""
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from .. import alerts, workflow
from ..causes.inbox_page import answers_for, own_department
from ..permissions import branch_allowed, can, role_of
from .common import may_work, visible
from .who_agrees import approvers
from .who_charges import chargers


def _workers(claim):
    """Whoever answers `claim` for its department: those of them who have its branch, or all of them when none has
    (the warehouse works for every branch). Someone above the departments is told only when the department has nobody,
    and the system admins only when there is nobody else: a claim never goes to no one."""
    users = [u for u in get_user_model().objects.filter(is_active=True).select_related("profile")
             if may_work(u, claim)]
    own = [u for u in users if own_department(u)]
    if own:
        return [u for u in own if branch_allowed(u, claim.branch)] or own
    return [u for u in users if role_of(u) != "admin"] or users


def _charged(claim):
    """The people of the department the score counts on: those who have the branch, or all of them when none has."""
    if not claim.charge_dept_id:
        return []
    users = [u for u in get_user_model().objects.filter(is_active=True).select_related("profile")
             if can(u, "claim.view") and claim.charge_dept_id in answers_for(u)]
    return [u for u in users if branch_allowed(u, claim.branch)] or users


def people(claim, codes):
    """The people behind the «who» codes (alert_list.WHO, jobs and departments) who may see `claim`, each once."""
    pol = workflow.policy("quality")
    found = alerts.job_people(codes)   # their branches are checked below
    if "workers" in codes:
        found += _workers(claim)
    if "approver" in codes and claim.policy.approve:
        found += [u for u in approvers(claim)   # the admins stand in only while it really waits for someone
                  if claim.state == "approve" or role_of(u) != "admin"]
    if "quality" in codes:
        found += chargers(claim)
    if "charged" in codes:
        found += _charged(claim)
    if "opener" in codes and claim.opened_by and claim.opened_by.is_active:
        found.append(claim.opened_by)
    if "branch" in codes:
        found += workflow.branch_managers(claim.branch, pol)
    if "ops" in codes or "sector" in codes:
        ops, sector = workflow.followers(claim.branch, pol)
        found += (ops if "ops" in codes else []) + (sector if "sector" in codes else [])
    return [u for u in {u.pk: u for u in found}.values()
            if visible(u).filter(pk=claim.pk).exists()]


def ltr(text):
    """A date or number kept in one piece inside Arabic text."""
    return f"\u2066{text}\u2069"


def when(claim):
    """The claim's deadline as said in the alerts: the day it is to be done, or the time to answer by."""
    if claim.due:
        return ltr(f"{claim.due:%d/%m}")
    return ltr(f"{timezone.localtime(claim.deadline):%d/%m %H:%M}") if claim.deadline else "—"


def tell(claim, code, skip=None, **values):
    """Send the alert `code` about `claim` to whoever its settings say (nobody when it is switched off)."""
    values = {"الفرع": claim.branch.name, "المعدة": claim.equipment, "المشكلة": claim.problem[:100],
              "الاستعجال": claim.urgency_name, "الميعاد": when(claim), "الحالة": claim.state_label,
              "الجهة": claim.side, "النوع": claim.get_kind_display(), "صاحب البلاغ": claim.opener, **values}
    text = alerts.text(f"claims.{code}", **values)
    if text:
        workflow.notify(people(claim, alerts.who(f"claims.{code}")), text, reverse("claim_detail", args=[claim.pk]),
                        skip=skip)


def tell_batch(batch, claims, skip=None):
    """One alert per person about the claims of `batch` that wait for approval, naming only the ones they may see."""
    theirs = {}
    for claim in claims:
        for user in people(claim, alerts.who("claims.approve_batch")):
            theirs.setdefault(user, []).append(claim)
    for user, mine in theirs.items():
        text = alerts.text("claims.approve_batch", الفرع=batch.branch.name, العدد=ltr(len(mine)),
                           المشاكل="، ".join(c.equipment for c in mine)[:200], **{"صاحب البلاغ": mine[0].opener})
        if text:
            workflow.notify([user], text, reverse("claim_batch", args=[batch.pk]), skip=skip)
