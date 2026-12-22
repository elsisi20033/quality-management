"""Who hears of a claim, and telling them."""
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from .. import alerts, workflow
from ..permissions import branch_allowed, can, role_of


def _workers():
    """Whoever answers the claims for maintenance. The system admins may do everything, so they are told only when
    nobody else has the permission: a claim never goes to no one."""
    users = [u for u in get_user_model().objects.filter(is_active=True).select_related("profile")
             if can(u, "claim_work.edit")]
    return [u for u in users if role_of(u) != "admin"] or users


def people(claim, codes):
    """The people behind the «who» codes (alert_list.WHO, jobs and departments) who may see `claim`, each once."""
    pol = workflow.policy("quality")
    found = alerts.job_people(codes)   # their branches are checked below
    if "workers" in codes:
        found += _workers()
    if "opener" in codes and claim.opened_by and claim.opened_by.is_active:
        found.append(claim.opened_by)
    if "branch" in codes:
        found += workflow.branch_managers(claim.branch, pol)
    if "ops" in codes or "sector" in codes:
        ops, sector = workflow.followers(claim.branch, pol)
        found += (ops if "ops" in codes else []) + (sector if "sector" in codes else [])
    return [u for u in {u.pk: u for u in found}.values()
            if can(u, "claim.view") and branch_allowed(u, claim.branch)]


def ltr(text):
    """A date or number kept in one piece inside Arabic text."""
    return f"\u2066{text}\u2069"


def when(claim):
    """The claim's deadline as said in the alerts: the day it is to be repaired, or the time to answer by."""
    if claim.due:
        return ltr(f"{claim.due:%d/%m}")
    return ltr(f"{timezone.localtime(claim.deadline):%d/%m %H:%M}") if claim.deadline else "—"


def tell(claim, code, skip=None, **values):
    """Send the alert `code` about `claim` to whoever its settings say (nobody when it is switched off)."""
    text = alerts.text(f"claims.{code}", الفرع=claim.branch.name, المعدة=claim.equipment,
                       المشكلة=claim.problem[:100], الاستعجال=claim.urgency_name, الميعاد=when(claim),
                       الحالة=claim.get_state_display(), **values)
    if text:
        workflow.notify(people(claim, alerts.who(f"claims.{code}")), text, reverse("claim_detail", args=[claim.pk]),
                        skip=skip)
