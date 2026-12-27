"""The problems that wait on maintenance: the claims sent to it, and the open items of the reports. Both are turned into
a `Problem`, so the page and the PDF show them the same way."""
from django.db.models import Q, prefetch_related_objects
from django.urls import reverse
from django.utils import timezone

from ..claims import open_actions, visible
from ..models import Claim, ClaimSettings, EvaluationLine, MaintenanceType
from ..permissions import allowed_branches, can


class Problem:
    """One problem. `record` is the Claim or the report's line it came from; `key` names it on the form («c12», «l45»)."""

    def __init__(self, key, record, branch, date, subject, text, source, url):
        self.key, self.record, self.branch, self.date = key, record, branch, date
        self.subject, self.text, self.source, self.url = subject, text, source, url
        self.type = record.maint_type   # a MaintenanceType, or None: not sorted yet
        self.remembered = False         # the type is last time's: nobody picked it for this one yet

    @property
    def is_claim(self):
        return isinstance(self.record, Claim)

    @property
    def photos(self):
        """The photos of the problem (not the ones taken after a repair)."""
        return [p for p in self.record.photos.all() if not getattr(p, "after", False)]


def maintenance_claims(user):
    """The claims maintenance has to work on now, of those `user` may see. Never the staff ones: they may name a person,
    and the report goes outside the company."""
    department = ClaimSettings.get().department_id
    ours = Q(kind="maintenance", dept__isnull=True)
    if department:
        ours |= Q(dept=department)
    return visible(user).filter(ours, state__in=Claim.WITH_DEPT).exclude(kind="staff")


def _from_claims(user, branches):
    claims = maintenance_claims(user).filter(branch__in=branches).prefetch_related("photos")
    return [Problem(f"c{c.pk}", c, c.branch, timezone.localdate(c.opened_at), c.equipment, c.problem, "بلاغ من الفرع",
                    reverse("claim_detail", args=[c.pk])) for c in claims]


def _from_reports(user, branches, claimed):
    """The open items of the reports. An item found in several visits is shown once, as the newest visit found it; one
    whose problem is among the claims (`claimed`: their ids) is left to its claim."""
    newest, open_now = {}, open_actions(user, branches)
    prefetch_related_objects([action.line for action, _ in open_now], "photos")
    for action, url in open_now:
        line, e = action.line, action.evaluation
        if line.claim_id in claimed:
            continue
        same = (e.branch_id, line.item_id or line.item_name)
        if same not in newest or (e.date, line.pk) > (newest[same].date, newest[same].record.pk):
            newest[same] = Problem(f"l{line.pk}", line, e.branch, e.date, line.item_name, line.note, e.kind_label, url)
    return list(newest.values())


def _remember(found):
    """Gives a report's item that isn't sorted yet the type picked for the same item in an earlier visit of its branch."""
    new = [p for p in found if not p.is_claim and p.record.maint_type_id is None and p.record.item_id]
    if not new or not ClaimSettings.get().sort_remember:
        return
    earlier = (EvaluationLine.objects.filter(maint_type__active=True, item__in={p.record.item_id for p in new},
                                             evaluation__branch__in={p.branch.pk for p in new})
               .order_by("evaluation__date", "pk").values_list("evaluation__branch_id", "item_id", "maint_type_id"))
    last = {(branch, item): kind for branch, item, kind in earlier}
    types = MaintenanceType.objects.in_bulk(set(last.values()))
    for p in new:
        p.type = types.get(last.get((p.branch.pk, p.record.item_id)))
        p.remembered = p.type is not None


def problems(user):
    """Every problem on maintenance that `user` may see, by branch, oldest first."""
    branches = list(allowed_branches(user).values_list("pk", flat=True))
    claims = _from_claims(user, branches)
    reports = _from_reports(user, branches, {p.record.pk for p in claims})
    _remember(reports)
    return sorted(claims + reports, key=lambda p: (p.branch.name, p.branch.pk, p.date, p.key))


def types_for(found):
    """The types to show: the working ones, and a stopped one as long as a problem still has it."""
    used = {p.type.pk for p in found if p.type}
    return [t for t in MaintenanceType.objects.all() if t.active or t.pk in used]


def may_sort(user, claim):
    """May pick the type of this claim (shown on the claim's own page too)."""
    return can(user, "maint.edit") and maintenance_claims(user).filter(pk=claim.pk).exists()


def may_see_line(user, line):
    """Is this report line among the problems this person sees here? Then its photos open for them too, even when the
    report itself is of a kind they don't open."""
    if not can(user, "maint.view"):
        return False
    branch = line.evaluation.branch_id
    return (allowed_branches(user).filter(pk=branch).exists()
            and any(action.line_id == line.pk for action, _ in open_actions(user, [branch])))
