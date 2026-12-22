"""The rules of the early warnings: which branches have a rating that dropped or more complaints than usual, now.
Nothing is saved or sent here (watch.py does that)."""
import datetime
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from django.db.models import Count, Min

from ..dashboard import _avg, load_visits
from ..models import Branch, Complaint, report_types


@dataclass
class Found:
    """One branch that needs a warning. `before` / `now`: percentages for «score», numbers of complaints for
    «complaints»; `span`: how many visits (or days) `now` is about."""
    branch: Branch
    kind: str
    report: str
    before: Decimal
    now: Decimal
    span: int

    @property
    def key(self):
        return self.branch.pk, self.kind, self.report


def find(settings, today):
    """Every warning that is true today, by the settings."""
    branches = list(Branch.objects.filter(active=True))
    found = []
    if settings.score_on:
        kinds = [k for k, t in report_types().items() if k in (settings.kinds or []) and t.active and not t.by_chain]
        for kind in kinds:
            found += _dropped(branches, kind, settings, today)
    if settings.complaints_on:
        found += _more_complaints(branches, settings, today)
    return found


def _dropped(branches, kind, s, today):
    """Branches whose last visits average at least «drop_points» under the visits before them. Approved visits only:
    the warning goes to people who don't see a report before its approval."""
    start = today - datetime.timedelta(days=s.look_back_days - 1)
    by_branch = defaultdict(list)
    for v in load_visits([b.pk for b in branches], start, today, kind, hide=True):   # oldest first
        by_branch[v["branch"]].append(v["pct"])
    out = []
    for b in branches:
        pcts = by_branch[b.pk]
        recent = pcts[-s.recent_visits:]
        earlier = pcts[:-s.recent_visits][-s.base_visits:]
        if len(earlier) < s.base_visits:   # too few visits to say what is usual for this branch
            continue
        before, now = _avg(earlier), _avg(recent)
        if before - now >= s.drop_points:
            out.append(Found(b, "score", kind, before, now, s.recent_visits))
    return out


def _counts(complaints, start, end):
    """{branch id: complaints dated from `start` to `end`}."""
    return dict(complaints.filter(date__gte=start, date__lte=end).values_list("branch_id").annotate(Count("id")))


def _more_complaints(branches, s, today):
    """Branches with more complaints in the last «complaint_days» days than usual (the average of the periods of the
    same length before). A complaint that couldn't be verified isn't counted against the branch."""
    complaints = Complaint.objects.exclude(verified="no").order_by()
    day = datetime.timedelta(days=1)
    start = today - (s.complaint_days - 1) * day
    base_start = start - s.complaint_periods * s.complaint_days * day
    # recording complaints started after that: there is no «usual» yet, and every branch would look worse
    first = complaints.aggregate(first=Min("date"))["first"]
    if first is None or first > base_start:
        return []
    recent, earlier = _counts(complaints, start, today), _counts(complaints, base_start, start - day)
    out = []
    for b in branches:
        now = recent.get(b.pk, 0)
        usual = Decimal(earlier.get(b.pk, 0)) / s.complaint_periods
        if now >= s.complaint_min and now >= usual * (100 + s.complaint_rise) / 100:
            out.append(Found(b, "complaints", "", usual.quantize(Decimal("0.1")), Decimal(now), s.complaint_days))
    return out
