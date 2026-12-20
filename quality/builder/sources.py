"""«صانع التقارير»: every kind of data it offers, in the order shown, and which of them a person may use.

A kind of data that is switched off in «الإعدادات العامة › صانع التقارير» isn't offered to anyone."""
from collections import OrderedDict

from ..general import current as general
from .src_other import COMPLAINTS, PLAN, SUPPLIERS
from .src_reports import ACTIONS, LINES, REPORTS

SOURCES = OrderedDict((s.key, s) for s in (REPORTS, LINES, ACTIONS, COMPLAINTS, SUPPLIERS, PLAN))


def available(user):
    """The kinds of data this person may build a report from: switched on in the settings and allowed to them."""
    on = general().builder_sources
    on = SOURCES.keys() if on is None else on
    return [s for key, s in SOURCES.items() if key in on and s.may(user)]
