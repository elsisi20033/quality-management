"""The filters of the maintenance page and its PDF, read from the page's address: the type, the branch and the period
(by the day the problem was found)."""
from urllib.parse import urlencode

from django.utils.dateparse import parse_date

KEYS = ("type", "branch", "from", "to")
UNSORTED = "none"   # `type` for the problems nobody has sorted yet


def _date(text):
    try:
        return parse_date(text)
    except ValueError:   # written as a date but there is no such day (2026-02-31)
        return None


class Filters:
    def __init__(self, params):
        self.values = {k: str(params.get(k) or "") for k in KEYS}
        self.type, self.branch = self.values["type"], self.values["branch"]
        self.start, self.end = _date(self.values["from"]), _date(self.values["to"])
        if self.start and self.end and self.start > self.end:
            self.start, self.end = self.end, self.start

    def query(self, **changes):
        """The address of the same page with some filters changed («?type=…&branch=…»)."""
        return "?" + urlencode({k: v for k, v in {**self.values, **changes}.items() if v})

    def in_scope(self, found):
        """The problems of the chosen branch and period, whatever their type."""
        return [p for p in found
                if (not self.branch or str(p.branch.pk) == self.branch)
                and (not self.start or p.date >= self.start) and (not self.end or p.date <= self.end)]

    def of_type(self, found):
        """The problems of the chosen type."""
        if not self.type:
            return found
        return [p for p in found if (str(p.type.pk) if p.type else UNSORTED) == self.type]
