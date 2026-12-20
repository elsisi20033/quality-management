"""«صانع التقارير»: what a column is (`Field`), what a kind of data is (`Source`), and how a value is shown.

A Field is one thing a report can show, filter on or group by (the branch, the date, the percentage …). It reads
one database column (`path`, as in `.values()`), or is worked out from other columns (`compute`). A Source is one
kind of data (reports, complaints, suppliers …): who may use it, the rows this person may see, and its fields."""
import datetime
from decimal import Decimal

from ..dashboard import AR_MONTHS_SHORT
from ..models import week_start

# the kinds of field, and the comparisons a filter on each may use
OPS = {
    "eq": "=", "ne": "≠", "has": "فيها", "gte": "≥", "lte": "≤", "empty": "فاضية", "filled": "مش فاضية",
}
KIND_OPS = {
    "text": ["has", "eq", "ne", "empty", "filled"],
    "pick": ["eq", "ne", "empty", "filled"],     # text with a short list of values to pick from
    "choice": ["eq", "ne"],
    "num": ["gte", "lte", "eq"],
    "pct": ["gte", "lte"],
    "date": ["gte", "lte", "eq"],
    "bool": ["eq"],
}

# a date can be grouped by day, week, month or year
PERIODS = [("day", "يوم"), ("week", "أسبوع"), ("month", "شهر"), ("year", "سنة")]


class Field:
    """One column. `kind`: text / pick / choice / num / pct / date / bool. `choices`: (value, label) pairs, or a
    function of the user giving them (for «choice»). `compute`: a function of the row (the values of `needs`) for a
    field that isn't a database column: it can't be filtered on. `allowed`: a function of the user, for a field
    only some people may see. `words`: what a «bool» field shows for yes and no, in words that fit it («اتعوّض» /
    «ماتعوّضش»); its totals use the first («نسبة «اتعوّض»»). `show`: a function (value, user) -> what is shown (e.g. stars for a phone)."""

    def __init__(self, key, label, kind="text", path=None, choices=None, compute=None, needs=(), allowed=None,
                 show=None, default=False, words=("تم", "لأ")):
        self.key, self.label, self.kind = key, label, kind
        self.path = None if compute else (path or key)
        self.choices, self.compute, self.needs = choices, compute, tuple(needs)
        self.allowed, self.show, self.default = allowed, show, default
        self.yes, self.no = words

    @property
    def filterable(self):
        return self.compute is None

    @property
    def numeric(self):
        return self.kind in ("num", "pct")

    @property
    def yes_no(self):
        """The two values of a «bool» field to pick from in a filter."""
        return [("1", self.yes), ("0", self.no)]

    def options(self, user):
        """The (value, label) pairs of a «choice» field for this user."""
        return list(self.choices(user) if callable(self.choices) else self.choices or [])

    def text(self, value, user, labels=None):
        """The value as shown on the page."""
        if self.show:
            value = self.show(value, user)
        if value is None or value == "":
            return "—"
        if labels is not None and self.kind == "choice":
            return labels.get(value, value)
        if self.kind == "bool":
            return self.yes if value else self.no
        if self.kind == "date":
            return value.strftime("%Y-%m-%d") if hasattr(value, "strftime") else str(value)
        if self.numeric:
            return number(value)
        return str(value)


class Source:
    """One kind of data. `rows(user)`: the rows this person may see (a queryset). `may(user)`: may use it at all.
    `date`: the key of the field the period applies to; `branch`: the path of the branch (None = no branch)."""

    def __init__(self, key, label, icon, help, fields, rows, may, date, branch=None):
        self.key, self.label, self.icon, self.help = key, label, icon, help
        self.all_fields = fields
        self.rows, self.may, self.date, self.branch = rows, may, date, branch

    def fields(self, user):
        """{key: Field} this user may see."""
        return {f.key: f for f in self.all_fields if f.allowed is None or f.allowed(user)}


def number(value):
    """12, 12.5 (one decimal at most), with no trailing .0."""
    if isinstance(value, (float, Decimal)):
        value = round(float(value), 1)
        return str(int(value)) if value == int(value) else str(value)
    return str(value)


def bucket(day, period):
    """(sort key, label) of the day / week / month / year `day` falls in."""
    if not isinstance(day, datetime.date):
        return ("", "—")
    if isinstance(day, datetime.datetime):
        day = day.date()
    if period == "year":
        return (str(day.year), str(day.year))
    if period == "month":
        return (f"{day.year}-{day.month:02d}", f"{AR_MONTHS_SHORT[day.month - 1]} {day.year}")
    if period == "week":
        start = week_start(day)
        return (start.isoformat(), f"أسبوع {start.day}/{start.month}/{start.year}")
    return (day.isoformat(), day.isoformat())


def person(prefix):
    """The fields to read for a person's name (first name, else the user name) and how to join them."""
    return (f"{prefix}__first_name", f"{prefix}__username")


def name_of(row, prefix):
    return row.get(f"{prefix}__first_name") or row.get(f"{prefix}__username") or ""
