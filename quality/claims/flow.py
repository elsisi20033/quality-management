"""A claim's steps: opened by the branch, answered by its department (approval.py: the steps before that),
confirmed or sent back by the branch, and told about when it is late. Each step is written in the claim's log."""
import datetime

from django.db import transaction
from django.utils import timezone

from .. import workflow
from ..models import Claim, ClaimBatch, ClaimPhoto, ClaimPolicy, ClaimSettings
from .telling import ltr, tell, tell_batch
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
    """A new claim (`fields`: kind, equipment, problem, interim, item, urgency, suggested …). It goes to
    whoever approves its kind, or straight to its department when its kind isn't approved or it is urgent
    (ClaimPolicy). With a `batch`, whoever approves is told once about all of it (open_batch)."""
    claim = Claim(branch=branch, opened_by=user, **fields)
    claim.urgency_name = claim.urgency.name if claim.urgency else ""
    skips = goes_straight(claim)
    if skips:
        claim.deadline = answer_by(claim, claim.opened_at)
        claim.dept = ClaimSettings.get().hr_department if claim.is_staff else None
    else:
        wait_for_approval(claim)
    claim.save()
    add_photos(claim, photos)
    log(claim, user, "فتح البلاغ")
    if skips:
        tell(claim, "new", skip=user)
        if claim.policy.approve:
            log(claim, None, "عاجل: راح للإدارة من غير ما يستنى الاعتماد")
            tell(claim, "skipped", skip=user)
    elif not claim.batch:
        tell(claim, "approve", skip=user)
    ask_quality(claim, user)
    return claim


def goes_straight(claim):
    """Doesn't wait for approval. An operations claim always does: whoever approves it picks its department."""
    pol = claim.policy
    urgent = pol.urgent_skips and claim.urgency and claim.urgency.urgent
    return not claim.is_ops and bool(urgent or not pol.approve)


@transaction.atomic
def open_batch(user, branch, problems):
    """Several claims sent together. `problems`: one (photos, fields) per claim, as open_claim takes them."""
    batch = ClaimBatch.objects.create(branch=branch, opened_by=user)
    opened = [open_claim(user, branch, photos, batch=batch, **fields) for photos, fields in problems]
    tell_batch(batch, [c for c in opened if c.state == "approve"], skip=user)
    return batch


def ask_quality(claim, user):
    """A department has the claim now: the quality team is asked which item it affects and who it counts on."""
    if waits_for_quality(claim):
        tell(claim, "charge", skip=user)


@transaction.atomic
def work(claim, user, state, due=None, note="", photos=()):
    """The department's answer: the state («working», «parts» or «fixed»), the day it will be done, and a note."""
    claim.state = state
    text = claim.state_label
    done = state == "fixed" and not claim.policy.branch_confirms   # nobody has to confirm it: it closes now
    if state == "fixed":
        claim.fixed_at = timezone.now()
        if done:
            claim.state, claim.closed_at = "closed", claim.fixed_at
            text = "المشكلة اتحلت، والبلاغ اتقفل"
    elif due != claim.due:
        claim.due, claim.deadline, claim.late_step = due, _end_of(due), 0
        text += f" · الميعاد {ltr(f'{due:%Y-%m-%d}')}"
    claim.save()
    add_photos(claim, photos, after=True)
    log(claim, user, text + (f" · {note}" if note else ""))
    tell(claim, "done" if done else "fixed" if state == "fixed" else "answered", skip=user)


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
    hours = {kind: ClaimPolicy.get(kind).escalate_hours for kind, _ in Claim.KINDS}
    told = 0
    late = Claim.objects.filter(state__in=Claim.TIMED, late_step__lt=2, deadline__lt=now, branch__active=True)
    for claim in late.select_related("branch", "opened_by", "urgency", "dept"):
        if claim.late_step == 0 and _take(claim, 1):
            tell(claim, "approve_late" if claim.state == "approve" else "late")
            told += 1
        elif claim.late_step == 1 and claim.deadline + datetime.timedelta(hours=hours[claim.kind]) < now and _take(claim, 2):
            log(claim, None, "اتصعّد: الميعاد عدى والمشكلة لسه موجودة")
            tell(claim, "escalated")
            told += 1
    return told


# imported last: approval.py uses the steps above
from .approval import wait_for_approval  # noqa: E402
