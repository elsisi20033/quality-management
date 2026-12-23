"""A claim's steps: opened by the branch, answered by its department (approval.py: the steps before that),
confirmed or sent back by the branch, and told about when it is late. Each step is written in the claim's log."""
import datetime

from django.db import transaction
from django.utils import timezone

from .. import workflow
from ..models import Claim, ClaimPhoto, ClaimSettings
from .telling import ltr, tell
from .who_charges import waits_for_quality


def log(claim, user, text):
    claim.events.create(user=user, text=text[:500])


def add_photos(claim, photos, after=False):
    """`photos`: [(the shrunk image, its size before)] as images.shrink gives them."""
    for content, original in photos:
        ClaimPhoto.objects.create(claim=claim, after=after, image=content, size_bytes=content.size,
                                  original_bytes=original)


def answer_by(claim, now):
    """When the department has to answer: the hours of the claim's urgency from `now`."""
    hours = claim.urgency.hours if claim.urgency else 24
    return workflow.add_hours(now, hours, ClaimSettings.get())


def _end_of(day):
    return timezone.make_aware(datetime.datetime.combine(day, datetime.time(23, 59, 59)))


@transaction.atomic
def open_claim(user, branch, photos=(), **fields):
    """A new claim (`fields`: kind, equipment, problem, interim, item, urgency, suggested). A maintenance one goes
    straight to maintenance, an operations one to whoever approves them."""
    claim = Claim(branch=branch, opened_by=user, **fields)
    claim.urgency_name = claim.urgency.name if claim.urgency else ""
    if claim.is_ops:
        wait_for_approval(claim)
    else:
        claim.deadline = answer_by(claim, claim.opened_at)
    claim.save()
    add_photos(claim, photos)
    log(claim, user, "فتح البلاغ")
    tell(claim, "approve" if claim.is_ops else "new", skip=user)
    ask_quality(claim, user)
    return claim


def ask_quality(claim, user):
    """A department has the claim now: the quality team is asked which item it affects and who it counts on."""
    if waits_for_quality(claim):
        tell(claim, "charge", skip=user)


@transaction.atomic
def work(claim, user, state, due=None, note="", photos=()):
    """The department's answer: the state («working», «parts» or «fixed»), the day it will be done, and a note."""
    claim.state = state
    text = claim.state_label
    if state == "fixed":
        claim.fixed_at = timezone.now()
    elif due != claim.due:
        claim.due, claim.deadline, claim.late_step = due, _end_of(due), 0
        text += f" · الميعاد {ltr(f'{due:%Y-%m-%d}')}"
    claim.save()
    add_photos(claim, photos, after=True)
    log(claim, user, text + (f" · {note}" if note else ""))
    tell(claim, "fixed" if state == "fixed" else "answered", skip=user)


@transaction.atomic
def confirm(claim, user):
    """The branch says it is solved: the claim closes. The same problem later needs a new claim."""
    claim.state, claim.closed_at = "closed", timezone.now()
    claim.save()
    log(claim, user, "أكّد إن المشكلة اتحلت، والبلاغ اتقفل")
    tell(claim, "closed", skip=user)


@transaction.atomic
def reopen(claim, user, reason):
    """The branch says it isn't fixed: back to the department, and its time to answer starts again."""
    claim.state, claim.due, claim.fixed_at, claim.late_step = "new", None, None, 0
    claim.reopened += 1
    claim.deadline = answer_by(claim, timezone.now())
    claim.save()
    log(claim, user, f"المشكلة لسه موجودة: {reason}")
    tell(claim, "reopened", skip=user, السبب=reason[:150])


def _take(claim, step):
    """True for the one request that tells about this step (the others find it already moved)."""
    return Claim.objects.filter(pk=claim.pk, late_step=step - 1, state__in=Claim.TIMED).update(
        late_step=step) == 1


def sweep(now=None):
    """Tells once about each claim whose time passed, and once more to those above when it stays late (called by
    reminders.run_soon). Returns how many alerts it was about."""
    s = ClaimSettings.get()
    if not s.enabled:
        return 0
    now = now or timezone.now()
    told = 0
    late = Claim.objects.filter(state__in=Claim.TIMED, late_step__lt=2, deadline__lt=now, branch__active=True)
    for claim in late.select_related("branch", "opened_by", "urgency", "dept"):
        if claim.late_step == 0 and _take(claim, 1):
            tell(claim, "approve_late" if claim.state == "approve" else "late")
            told += 1
        elif claim.late_step == 1 and claim.deadline + datetime.timedelta(hours=s.escalate_hours) < now and _take(claim, 2):
            log(claim, None, "اتصعّد: الميعاد عدى والمشكلة لسه موجودة")
            tell(claim, "escalated")
            told += 1
    return told


# imported last: approval.py uses the steps above
from .approval import wait_for_approval  # noqa: E402
