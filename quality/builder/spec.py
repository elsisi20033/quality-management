"""«صانع التقارير»: the choices of one report (which data, columns, period, branches, filters, grouping, totals),
read from the page's address and written back to it. A saved report keeps that address (SavedReport.query)."""
import datetime
from urllib.parse import urlencode

from django.utils import timezone

from ..general import current as general
from .fields import KIND_OPS, PERIODS

# what can be worked out over a group of rows, per kind of field
AGGS = [("avg", "متوسط"), ("sum", "مجموع"), ("min", "أقل"), ("max", "أعلى"), ("yes", "عدد"), ("rate", "نسبة")]
KIND_AGGS = {"num": ("sum", "avg", "min", "max"), "pct": ("avg", "min", "max"), "bool": ("yes", "rate")}
AGG_LABELS = dict(AGGS)
MAX_FILTERS = 10   # filter rows read from one address


def measure_options(fields):
    """[(key, label)] of the totals that can be worked out for these fields, e.g. ("avg:pct", "متوسط النسبة %"),
    ("rate:compensated", "نسبة «اتعوّض»"): a yes / no field is counted by its «yes» word."""
    return [(f"{agg}:{f.key}", f"{AGG_LABELS[agg]} " + (f"«{f.yes}»" if f.kind == "bool" else f.label))
            for f in fields.values() for agg in KIND_AGGS.get(f.kind, ())]


def _date(value):
    try:
        return datetime.date.fromisoformat(value or "")
    except ValueError:
        return None


class Spec:
    """One report's choices. `fields`: {key: Field} the person may use in this kind of data."""

    def __init__(self, source, fields):
        self.source, self.fields = source, fields
        today = timezone.localdate()
        self.end = today
        self.start = today - datetime.timedelta(days=general().builder_days - 1)
        self.columns = [k for k, f in fields.items() if f.default]
        self.branches = []
        self.filters = []          # [(field key, op, value)]
        self.groups = []           # [(field key, period or "")], at most two
        self.measures = []         # ["avg:pct", …]
        self.sort, self.desc = "", False

    @classmethod
    def read(cls, source, fields, data):
        """The choices in `data` (request.GET); anything unknown or not allowed is left out."""
        s = cls(source, fields)
        s.start = _date(data.get("from")) or s.start
        s.end = _date(data.get("to")) or s.end
        if s.start > s.end:
            s.start, s.end = s.end, s.start
        cols = [k for k in data.getlist("c") if k in fields]
        if cols or data.get("run"):
            s.columns = list(dict.fromkeys(cols))
        s.branches = [int(b) for b in data.getlist("b") if b.isdigit()]
        for key, op, value in list(zip(data.getlist("fk"), data.getlist("fo"), data.getlist("fv")))[:MAX_FILTERS]:
            f = fields.get(key)
            if f and f.filterable and op in KIND_OPS[f.kind]:
                s.filters.append((key, op, value.strip()))
        for n in ("1", "2"):
            key = data.get("g" + n, "")
            if key in fields and key not in [g for g, _ in s.groups]:
                period = data.get("p" + n, "")
                period = period if fields[key].kind == "date" and period in dict(PERIODS) else (
                    "month" if fields[key].kind == "date" else "")
                s.groups.append((key, period))
        allowed = {k for k, _ in measure_options(fields)}
        s.measures = [m for m in dict.fromkeys(data.getlist("m")) if m in allowed]
        s.sort = data.get("sort", "")
        s.desc = data.get("desc") == "1"
        return s

    def query(self):
        """The choices as an address (without «?»), the same shape `read` takes."""
        pairs = [("data", self.source.key), ("run", "1"),
                 ("from", self.start.isoformat()), ("to", self.end.isoformat())]
        pairs += [("c", c) for c in self.columns] + [("b", b) for b in self.branches]
        for key, op, value in self.filters:
            pairs += [("fk", key), ("fo", op), ("fv", value)]
        for n, (key, period) in enumerate(self.groups, 1):
            pairs += [(f"g{n}", key)] + ([(f"p{n}", period)] if period else [])
        pairs += [("m", m) for m in self.measures]
        if self.sort:
            pairs += [("sort", self.sort)] + ([("desc", "1")] if self.desc else [])
        return urlencode(pairs)
