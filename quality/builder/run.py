"""«صانع التقارير»: running a report. Reads this person's rows of the chosen data (only what they may see), keeps
the period, branches and filters, then either lists the rows with the chosen columns or groups them (by branch,
month …) with a count and the chosen totals (average, sum …). The page, the chart and the Excel file show this."""
import datetime
from decimal import Decimal, InvalidOperation

from django.db.models import Q

from ..general import current as general
from ..general import grade
from .fields import bucket, number

COUNT = "count"


class Cell:
    """One value in the table: what is shown (`text`), the value itself (for Excel and sorting), and its colour
    (`tone`: good / mid / bad for a percentage)."""

    def __init__(self, text, value=None, tone=None):
        self.text, self.value, self.tone = text, value, tone


class Result:
    def __init__(self):
        self.headers, self.rows, self.total = [], [], None
        self.count = 0              # rows read (after the filters)
        self.truncated = False      # more rows than «أقصى صفوف يقراها التقرير»
        self.grouped = False
        self.chart = []             # [{label, value, text, width}] for the bars
        self.chart_label = ""       # what the bars show
        self.pct_columns = []       # column numbers (from 1) holding a percentage, for Excel
        self.summary = []           # [(name, Cell)]: the totals chosen over all the rows, when not grouped


# ── reading the rows ───────────────────────────────────────────────────────────────────────────────────────────

def _typed(field, value):
    """The text typed in a filter as the field's kind of value (None when it doesn't read as one)."""
    if field.kind in ("num", "pct"):
        try:
            typed = Decimal(value.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")))
        except InvalidOperation:
            return None
        # «1e999999» and «NaN» read as numbers too, but the database can't compare with them
        return typed if typed.is_finite() and abs(typed.adjusted()) < 15 and typed.as_tuple().exponent > -10 else None
    if field.kind == "date":
        try:
            return datetime.date.fromisoformat(value)
        except ValueError:
            return None
    if field.kind == "bool":
        return value == "1"
    return value


def _apply(qs, field, op, value):
    path = field.path
    if op in ("empty", "filled"):
        blank = Q(**{f"{path}__isnull": True}) | Q(**{path: ""})
        return qs.filter(blank) if op == "empty" else qs.exclude(blank)
    value = _typed(field, value)
    if value is None or value == "":
        return qs   # an unfinished filter row is ignored
    if op == "eq":
        return qs.filter(**{path: value})
    if op == "ne":
        return qs.exclude(**{path: value})
    lookup = {"has": "icontains", "gte": "gte", "lte": "lte"}[op]
    return qs.filter(**{f"{path}__{lookup}": value})


def _used(spec):
    """The fields the report needs: its columns, the grouping and the totals."""
    measured = [m.split(":")[1] for m in spec.measures]
    keys = [g for g, _ in spec.groups] + measured if spec.groups else spec.columns + measured
    return [spec.fields[k] for k in dict.fromkeys(keys) if k in spec.fields]


def read_rows(user, spec, limit):
    """[{field key: value}] of the report, at most `limit` (+1 to tell it was cut)."""
    src = spec.source
    qs = src.rows(user)
    date_path = spec.fields[src.date].path
    qs = qs.filter(**{f"{date_path}__gte": spec.start, f"{date_path}__lte": spec.end})
    if spec.branches and src.branch:
        qs = qs.filter(**{f"{src.branch}__in": spec.branches})
    for key, op, value in spec.filters:
        qs = _apply(qs, spec.fields[key], op, value)
    used = _used(spec)
    paths = list(dict.fromkeys(p for f in used for p in ((f.path,) if f.path else f.needs)))
    sort = spec.fields.get(spec.sort)
    if not spec.groups and sort and sort.path:
        qs = qs.order_by(("-" if spec.desc else "") + sort.path, "-pk")
    else:
        qs = qs.order_by("-" + date_path, "-pk")
    rows = list(qs.values(*paths)[:limit + 1]) if paths else [{} for _ in qs.values("pk")[:limit + 1]]
    return [{f.key: (f.compute(r) if f.compute else r.get(f.path)) for f in used} for r in rows]


# ── showing them ───────────────────────────────────────────────────────────────────────────────────────────────

def _labels(field, user):
    return dict(field.options(user)) if field.kind == "choice" else None


def _tone(field, value):
    return grade(value) if field.kind == "pct" and value is not None else None


def _cell(field, value, user, labels):
    raw = value
    if field.kind == "choice":
        raw = labels.get(value, value)
    elif field.kind == "bool":
        raw = field.yes if value else field.no
    elif field.show:
        raw = field.show(value, user)
    return Cell(field.text(value, user, labels), raw, _tone(field, value))


def _list(user, spec, rows, out):
    cols = [spec.fields[k] for k in spec.columns if k in spec.fields]
    labels = {f.key: _labels(f, user) for f in cols}
    sort = spec.fields.get(spec.sort)
    if sort and not sort.path and sort.key in spec.columns:   # a worked-out column: sorted here
        rows.sort(key=lambda r: (r.get(sort.key) is None, r.get(sort.key) or ""), reverse=spec.desc)
    out.headers = [f.label for f in cols]
    out.pct_columns = [i for i, f in enumerate(cols, 1) if f.kind == "pct"]
    out.rows = [[_cell(f, r.get(f.key), user, labels[f.key]) for f in cols] for r in rows]


def _measure(agg, values):
    """One total over a group's values."""
    if agg in ("yes", "rate"):
        seen = [v for v in values if v is not None]
        yes = sum(1 for v in seen if v)
        return yes if agg == "yes" else (yes * 100.0 / len(seen) if seen else None)
    nums = [float(v) for v in values if v is not None]
    if not nums:
        return None
    return {"sum": sum(nums), "avg": sum(nums) / len(nums), "min": min(nums), "max": max(nums)}[agg]


def _totals(spec, rows):
    """[count, share %, each measure] over `rows`."""
    out = [len(rows), None]
    for m in spec.measures:
        agg, key = m.split(":")
        out.append(_measure(agg, [r.get(key) for r in rows]))
    return out


def _group(user, spec, rows, out):
    from .spec import measure_options
    gfields = [spec.fields[k] for k, _ in spec.groups]
    labels = {f.key: _labels(f, user) for f in gfields}
    groups = {}
    for r in rows:
        key = []
        for (k, period), f in zip(spec.groups, gfields):
            v = r.get(k)
            key.append(bucket(v, period) if period else (str(v if v is not None else ""), f.text(v, user, labels[k])))
        groups.setdefault(tuple(key), []).append(r)
    names = dict(measure_options(spec.fields))
    out.headers = [f.label for f in gfields] + ["العدد", "% من الإجمالي"] + [names[m] for m in spec.measures]
    out.pct_columns = [len(gfields) + 2] + [len(gfields) + 3 + i for i, m in enumerate(spec.measures)
                                             if m.startswith("rate:") or spec.fields[m.split(":")[1]].kind == "pct"]
    total = len(rows) or 1
    lines = []
    for key, members in groups.items():
        values = _totals(spec, members)
        values[1] = len(members) * 100.0 / total
        lines.append((key, values))
    order = spec.sort
    if order == COUNT or (not order and gfields[0].kind != "date"):
        lines.sort(key=lambda kv: kv[1][0], reverse=True if not order else spec.desc)
    elif order in spec.measures:
        i = 2 + spec.measures.index(order)
        lines.sort(key=lambda kv: (kv[1][i] is None, kv[1][i] or 0), reverse=spec.desc)
        if spec.desc:   # the empty ones stay last
            lines.sort(key=lambda kv: kv[1][i] is None)
    else:
        lines.sort(key=lambda kv: [k[0] for k in kv[0]], reverse=spec.desc)
    out.rows = [[Cell(label, label) for _, label in key] + _value_cells(spec, values) for key, values in lines]
    out.total = [Cell("الإجمالي")] + [Cell("")] * (len(gfields) - 1) + _value_cells(spec, _totals(spec, rows))
    out.total[len(gfields) + 1] = Cell("100%", 100.0)
    _chart(spec, lines, out)


def _value_cells(spec, values):
    cells = [Cell(number(values[0]), values[0]),
             Cell("" if values[1] is None else number(values[1]) + "%", values[1])]
    for m, v in zip(spec.measures, values[2:]):
        agg, key = m.split(":")
        pct = agg == "rate" or spec.fields[key].kind == "pct"
        text = "—" if v is None else number(v) + ("%" if pct else "")
        cells.append(Cell(text, v, grade(v) if pct and v is not None and agg != "rate" else None))
    return cells


def _summary(spec, rows, out):
    """Totals chosen without a grouping (e.g. «نسبة «اتعوّض»»): worked out over all the rows, shown above the list."""
    from .spec import measure_options
    if not spec.measures or not rows:
        return
    names = dict(measure_options(spec.fields))
    cells = _value_cells(spec, _totals(spec, rows))[2:]
    out.summary = [(names[m], cell) for m, cell in zip(spec.measures, cells)]


def _chart(spec, lines, out):
    """Bars for the groups: the first total chosen, else the count (in the table's order)."""
    i = 2 if spec.measures else 0
    pct = bool(spec.measures) and (spec.measures[0].startswith("rate:")
                                   or spec.fields[spec.measures[0].split(":")[1]].kind == "pct")
    out.chart_label = out.headers[len(spec.groups) + i]
    bars = [(" · ".join(label for _, label in key), values[i]) for key, values in lines[:general().builder_chart]]
    top = max((v for _, v in bars if v), default=0) or 1
    out.chart = [{"label": label, "value": v, "text": "—" if v is None else number(v) + ("%" if pct else ""),
                  "width": round((v or 0) * 100 / (100 if pct else top), 1)} for label, v in bars]


def run(user, spec, limit=None):
    """The report as `user` sees it. `limit`: the most rows read (at first «أقصى صفوف يقراها التقرير»)."""
    limit = limit or general().builder_rows
    rows = read_rows(user, spec, limit)
    out = Result()
    out.truncated = len(rows) > limit
    rows = rows[:limit]
    out.count = len(rows)
    out.grouped = bool(spec.groups)
    if out.grouped:
        _group(user, spec, rows, out)
    else:
        _list(user, spec, rows, out)
        _summary(spec, rows, out)
    return out
