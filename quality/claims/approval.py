"""The steps of a claim before it reaches a department: whoever approves it sends it to one,
asks for more details, or refuses it; the department may give it back when it isn't theirs."""
from django.db import transaction
from django.utils import timezone

from .. import workflow
from ..models import ClaimSettings
from .flow import add_photos, answer_by, ask_quality, log
from .telling import tell


def wait_for_approval(claim):
    """The claim waits for approval (not saved here): the hours of its kind, or of its urgency when shorter."""
    hours = claim.policy.approve_hours
    hours = min(hours, claim.urgency.hours) if claim.urgency else hours
    claim.state, claim.dept, claim.due, claim.late_step = "approve", None, None, 0
    claim.deadline = workflow.add_hours(timezone.now(), hours, ClaimSettings.get())


@transaction.atomic
def route(claim, user, dept, note=""):
    """Approved: sends it to `dept`, whose time to answer starts now."""
    now = timezone.now()
    claim.state, claim.late_step = "new", 0
    claim.dept = None if claim.is_maintenance else dept   # maintenance's is in the settings
    claim.routed_at = claim.routed_at or now
    claim.deadline = answer_by(claim, now)
    claim.save()
    log(claim, user, f"وافق ووجّهه لإدارة {dept.name}" + (f" · {note}" if note else ""))
    tell(claim, "new", skip=user)
    tell(claim, "accepted", skip=user)
    ask_quality(claim, user)


@transaction.atomic
def ask_details(claim, user, reason):
    """The approver needs more from the opener; nobody is late meanwhile."""
    claim.state, claim.deadline = "info", None
    claim.save()
    log(claim, user, f"رجّعه لصاحبه يكمّل التفاصيل: {reason}")
    tell(claim, "info", skip=user, السبب=reason[:150])


@transaction.atomic
def add_details(claim, user, text, photos=()):
    """The opener's answer, added to the problem; the claim is waiting for approval again."""
    claim.problem = f"{claim.problem}\n{text}"
    wait_for_approval(claim)
    claim.save()
    add_photos(claim, photos)
    log(claim, user, f"كمّل التفاصيل: {text}")
    tell(claim, "approve", skip=user)


@transaction.atomic
def refuse(claim, user, reason):
    """Refused: it ends here and never moves a score."""
    claim.state, claim.closed_at, claim.deadline = "rejected", timezone.now(), None
    claim.save()
    log(claim, user, f"رفض البلاغ: {reason}")
    tell(claim, "rejected", skip=user, السبب=reason[:150])


@transaction.atomic
def give_back(claim, user, reason):
    """The department says it isn't theirs: it waits to be sent somewhere else."""
    from_dept = claim.dept.name
    if claim.charge_dept_id == claim.dept_id:   # counted on a department it isn't about: the quality team decides again
        claim.charge, claim.charge_dept, claim.charged_at, claim.charged_by = "", None, None, None
    wait_for_approval(claim)
    claim.save()
    log(claim, user, f"{from_dept} رجّعته، مش تبعها: {reason}")
    tell(claim, "given_back", skip=user, السبب=reason[:150], الجهة=from_dept)
