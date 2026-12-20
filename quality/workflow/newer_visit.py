"""A newer visit settles the corrective actions an older visit of the same branch still waits for.

When a visit is approved while an older visit of the same branch (and the same report) is still in its corrective
action stages, the branch isn't asked to write an action for something the newer visit already looked at. Each such
item of the old visit is closed with one of two answers:

- «المشكلة اتكررت في زيارة يوم …»: still a problem in the newer visit, whose own corrective action is the one asked;
- «المشكلة اتحلت في زيارة يوم …»: not a problem any more.

When nothing is left to do in the old visit, it closes."""
from django.db.models import Q

from .deadlines import policy
from .people import capa_writers
from .telling import _log, alert, capa_url, name, notify

# the old visit's stages in which its corrective action is still waited for
CAPA_STAGES = ("capa", "capa_returned", "capa_ops", "capa_review")


def _done(a):
    """An action that needs nothing more: settled by a newer visit, accepted, or taken out by an accepted dispute."""
    return bool(a.superseded) or a.review == "accepted" or (a.dispute == "accepted" and not a.line.problem)


def _newer_q(e):
    """Visits made after `e` (a later day, or later on the same day)."""
    return Q(date__gt=e.date) | Q(date=e.date, pk__gt=e.pk)


def settle_with(old, new, user=None):
    """Close `old`'s open actions on the items `new` rated. Returns the actions it closed."""
    rated = {l.item_id: l for l in new.lines.all() if l.item_id}
    closed = []
    for a in old.actions.select_related("line"):
        if _done(a) or a.line.item_id not in rated:
            continue
        a.superseded = "recurring" if rated[a.line.item_id].problem else "fixed"
        a.superseded_by = new
        a.save(update_fields=["superseded", "superseded_by"])
        closed.append(a)
    if not closed:
        return []
    _log(old, user, "superseded", extra=[
        {"kind": "superseded", "section": a.line.section, "item": a.line.item_name, "new": a.superseded,
         "old": f"{new.date:%Y-%m-%d}"} for a in closed])
    pol = policy(old.kind)
    fixed = sum(1 for a in closed if a.superseded == "fixed")
    notify(capa_writers(old.branch, pol, old),
           alert("newer_visit", الجديدة=name(new), العدد=len(closed), القديمة=name(old), اتحلت=fixed,
                 اتكررت=len(closed) - fixed), capa_url(old), skip=user)
    actions = list(old.actions.select_related("line"))
    if all(_done(a) for a in actions) and not any(a.dispute == "open" for a in actions):
        close(old, user, pol=pol)
    return closed


def settle_older(e, user=None):
    """`e` was just approved: settle the older visits of its branch that still wait for a corrective action."""
    from ..models import Evaluation
    older = (Evaluation.objects.filter(branch_id=e.branch_id, kind=e.kind, status__in=CAPA_STAGES)
             .exclude(pk=e.pk).exclude(_newer_q(e)).select_related("branch"))
    return [a for old in older for a in settle_with(old, e, user)]


def settle_from_newer(e, user=None):
    """`e` was approved after a newer visit of its branch already was: that one settles `e`'s actions now."""
    from ..models import Evaluation
    newer = (Evaluation.objects.filter(_newer_q(e), branch_id=e.branch_id, kind=e.kind,
                                       status__in=(*CAPA_STAGES, "closed"))
             .exclude(pk=e.pk).order_by("-date", "-pk").first())
    return settle_with(e, newer, user) if newer else []


# imported last: steps.py calls this file, and this file closes visits with steps.close
from .steps import close  # noqa: E402
