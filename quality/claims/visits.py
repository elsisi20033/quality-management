"""The claims in a report: the ones that count for it, the supervisor's answer («نفس المشكلة المبلّغ عنها» or another
one), and moving the item's score from the branch to the department it counts on: the one the quality team chose
(charge.py), or the one that answers the claim as long as they haven't chosen.

A claim counts only on the items it is about, each in its own report, from when it was opened until its department says
it is fixed (after that the item is rated as usual); an operations one also needs to have been approved and sent to a
department before the visit. The item's problem counts as the reported one unless the supervisor says it is another
problem, and never for a claim the quality team left on the branch."""
import datetime

from django.db.models import Q
from django.utils import timezone

from ..models import Claim, ClaimSettings
from ..tracking import parse_point
from .common import charge_id, ready_kinds

CLAIM_FIELD = "claim_"   # the answer's name on the form: claim_<item id> = the claim's id, or 0 = another problem


def visit_start(evaluation, date, post=None):
    """When the visit began: as saved with the report, else when the phone opened the form, else now. A report dated
    on an earlier day began that day at the latest."""
    if evaluation is not None:
        start = evaluation.start_at or evaluation.created_at
    else:
        point = parse_point(post, prefix="geo_start_") if post else None
        start = point["at"] if point else _opened_at(post)
    if date is None:
        return start
    end_of_day = timezone.make_aware(datetime.datetime.combine(date, datetime.time(23, 59, 59)))
    return min(start, end_of_day)


def _opened_at(post):
    """When the form was opened, by the server's clock (`form_at`, for a phone that gives no location)."""
    now = timezone.now()
    try:
        at = datetime.datetime.fromtimestamp(int((post or {}).get("form_at", "")), tz=datetime.timezone.utc)
    except (ValueError, OverflowError, OSError):
        return now
    return at if now - datetime.timedelta(days=7) < at < now else now


def _before(s, branch, kind, start):
    """The branch's claims about an item of this report (`kind`) that weren't fixed when the visit began at `start`, by
    the kinds of claim switched on in the settings."""
    ready = ready_kinds(s)
    which = Q(pk__in=[])
    if "maintenance" in ready and s.score_on:
        which |= Q(kind="maintenance")
    if "operations" in ready and s.ops_score_on:
        which |= Q(kind="operations", dept__isnull=False, routed_at__lt=start)
    about = Q(item__kind=kind) | Q(more_items__kind=kind)
    return (Claim.objects.filter(which, about, branch=branch, opened_at__lt=start).distinct()
            .exclude(fixed_at__lte=start).exclude(closed_at__lte=start).exclude(state="rejected"))


def covering(branch, kind, start, evaluation=None):
    """The claims that count for this report, oldest first, with the ones already confirmed on its lines."""
    if branch is None:
        return []
    s = ClaimSettings.get()
    ids = set()
    if kind in (s.kinds or []):
        ids |= set(_before(s, branch, kind, start).exclude(charge="branch").values_list("pk", flat=True))
    if evaluation is not None:
        ids |= set(evaluation.lines.filter(claim__isnull=False).values_list("claim_id", flat=True))
    return list(Claim.objects.filter(pk__in=ids).select_related("urgency", "opened_by", "item", "branch", "dept", "charge_dept")
                .prefetch_related("photos", "more_items").order_by("opened_at", "pk"))


def left_on_branch(branch, kind, start):
    """The claims the quality team left on the branch: shown to the supervisor, but they move nothing."""
    s = ClaimSettings.get()
    if branch is None or kind not in (s.kinds or []):
        return []
    return list(_before(s, branch, kind, start).filter(charge="branch").select_related("item")
                .prefetch_related("more_items").order_by("opened_at", "pk"))


def by_item(claims, evaluation=None):
    """The claims to show on each item: {item id: [claims]}. A saved line keeps the claim it was saved with, even when
    the quality team chose other items for it since."""
    on = {(i.pk, c.pk) for c in claims for i in c.items}
    if evaluation is not None:
        on |= set(evaluation.lines.filter(claim__isnull=False, item__isnull=False).values_list("item_id", "claim_id"))
    found = {}
    for claim in claims:
        for item_id, pk in on:
            if pk == claim.pk:
                found.setdefault(item_id, []).append(claim)
    return found


def _may_move(item):
    """An item another department answers for isn't the branch's to begin with."""
    return not item.department_id


def read_answers(post, items, ratings, item_claims):
    """What the supervisor answered: ({item id: "0" or the claim's id}, {item id: Claim} for the same problem).
    Only items rated with a problem and with a claim about them (`item_claims`, from by_item) are asked. Without an
    answer it is the same problem as the oldest claim, as the page marks it."""
    answers, same = {}, {}
    for item in items:
        problem = item.pk in ratings and item.rating.is_problem(ratings[item.pk])
        claims = item_claims.get(item.pk)
        if not claims or not problem or not _may_move(item):
            continue
        answer = post.get(f"{CLAIM_FIELD}{item.pk}", "")
        if answer == "0":
            answers[item.pk] = "0"
            continue
        same[item.pk] = next((c for c in claims if str(c.pk) == answer), claims[0])
        answers[item.pk] = str(same[item.pk].pk)
    return answers, same


def mark_line(line, item, claim):
    """Who a report line counts on: the department the claim counts on when `claim` is confirmed as its problem,
    else the item's own department (empty = the branch). A line already moved keeps the department and the date it was moved with."""
    if line.problem and _may_move(item):
        if claim is not None and (line.claim_id == claim.pk or charge_id(claim)):
            if line.claim_id != claim.pk or not line.claimed_at:
                line.claim, line.claimed_at = claim, claim.opened_at
                line.department_id = charge_id(claim)
            return
        if line.claimed_at and line.claim_id is None:   # its claim was deleted since: the report stays as it was
            return
    line.claim, line.claimed_at = None, None
    line.department_id = item.department_id


def _saved_answers(evaluation, about):
    """The answers of a saved report, to show them again when it is edited."""
    out = {}
    for l in evaluation.lines.all():
        if l.claim_id:
            out[l.item_id] = str(l.claim_id)
        elif l.problem and l.item_id in about:
            out[l.item_id] = "0"
    return out


def _evidence(branch, date):
    """The branch's claims beside the item about documenting its requests: {"item", "count", "days"} or None."""
    s = ClaimSettings.get()
    if branch is None or not ready_kinds(s) or not s.evidence_item_id:
        return None
    since = date - datetime.timedelta(days=s.evidence_days)
    return {"item": s.evidence_item_id, "days": s.evidence_days,
            "count": Claim.objects.exclude(kind="staff").filter(branch=branch, opened_at__date__gte=since, opened_at__date__lte=date).count()}


def visit_claims(branch, kind, date, evaluation=None, post=None, answers=None):
    """What the «new report» page shows: the claims that count, the ones on each item and the answers so far."""
    start = visit_start(evaluation, date, post)
    claims = covering(branch, kind, start, evaluation)
    item_claims = by_item(claims, evaluation)
    if answers is None:
        answers = _saved_answers(evaluation, item_claims) if evaluation is not None else {}
    form_at = (post or {}).get("form_at") or int(timezone.now().timestamp())
    return {"visit_claims": claims, "branch_claims": left_on_branch(branch, kind, start),
            "claim_items": item_claims, "claim_answers": answers, "form_at": form_at,
            "claim_evidence": _evidence(branch, date or timezone.localdate())}
