"""The early warnings for the API: the branches whose rating dropped or whose complaints rose."""
import datetime

from django.utils import timezone

from ..api import _branch
from ..permissions import can
from .common import _need


def _warning(w):
    return {"id": w.pk, "branch": _branch(w.branch), "kind": w.kind, "kind_label": w.get_kind_display(),
            "report": w.report or None, "before": w.before, "now": w.now,
            "span": w.span, "started_at": w.started_at, "ended_at": w.ended_at}


def data_early_warnings(bqs, user=None):
    """The warnings open now and those that ended lately, on the branches and reports this person may see. Needs
    «الإنذار المبكر: يشوف»; the settings are given to who may change them."""
    from .. import early
    from ..models import EarlySettings
    _need(user, "early.view")
    s = EarlySettings.get()
    mine = early.visible(user)
    since = timezone.now() - datetime.timedelta(days=s.ended_days)
    out = {"enabled": s.enabled, "last_check": s.last_check,
           "open": [_warning(w) for w in mine.filter(ended_at=None)] if s.enabled else [],
           "ended": [_warning(w) for w in mine.filter(ended_at__gt=since).order_by("-ended_at")]}
    if can(user, "early.edit"):
        from ..early.setup_page import EarlyForm
        out["settings"] = [{"key": f, "name": str(s._meta.get_field(f).verbose_name), "value": getattr(s, f)}
                           for f in EarlyForm.Meta.fields]
    return out
