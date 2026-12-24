"""The claims («البلاغات») on the «الاعتماد» page, a tab for each kind: what waits for this person's approval (claims sent
together once, as one card), and the ones still open, with how far each has got."""
from .. import claims
from ..models import Claim
from ..permissions import can, role_of

MOST_ROWS = 100   # the open claims show at most this many (the soonest due first)
OPEN = ("info", *Claim.TIMED, "fixed")


def _cards(mine, back):
    """What waits, one card per claim or per batch: [{"batch" (or None), "mine": [claims], "c", "back"}]."""
    cards = {}
    for c in mine:
        key = ("batch", c.batch_id) if c.batch_id else ("claim", c.pk)
        cards.setdefault(key, {"batch": c.batch_id and c.batch, "mine": [], "c": c, "back": back})["mine"].append(c)
    for card in cards.values():
        if len(card["mine"]) == 1:   # one left of a batch is approved like any other
            card["batch"] = None
    return list(cards.values())


def part(user, show):
    """{"mine": cards, "counts": {kind: how many wait}, "tabs": [(kind, label)], "kind": the open tab's claims or None},
    or None for someone who neither approves claims nor follows the approvals."""
    if not can(user, "claim.view") or not (can(user, "claim.approve") or can(user, "approvals.view")):
        return None
    seen = claims.visible(user)
    mine = claims.waiting(user, seen.filter(state="approve").select_related("batch").order_by("deadline"))
    counts = {kind: sum(c.kind == kind for c in mine) for kind, _ in Claim.KINDS}
    ready = claims.ready_kinds()
    # a staff claim is only for some: no tab for the others, so it isn't asked about
    tabs = [(kind, f"{Claim.ICONS[kind]} بلاغات {label}") for kind, label in Claim.KINDS
            if (kind in ready and (kind != "staff" or can(user, "claim.approve") or role_of(user) == "admin"))
            or seen.filter(kind=kind, state__in=OPEN).exists()]
    opened = None
    if show in dict(tabs):
        rows = seen.filter(kind=show, state__in=OPEN)
        waits = {c.pk for c in mine}
        follow = list(rows.exclude(pk__in=waits).order_by("deadline")[:MOST_ROWS])
        opened = {"follow": follow, "with_dept": rows.filter(state__in=Claim.WITH_DEPT).count(),
                  "late": sum(c.late for c in rows), "label": dict(tabs)[show]}
        mine = [c for c in mine if c.kind == show]
    return {"mine": _cards(mine, show if opened else "all"), "counts": counts, "tabs": tabs, "kind": opened,
            "total": sum(counts.values())}
