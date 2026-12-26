"""The claims («البلاغات») on the «الاعتماد» page, a tab for each kind: what waits for this person's approval (claims sent
together once, as one card), and the ones still open, with how far each has got."""
from .. import claims
from ..models import Claim
from ..permissions import can, role_of

MOST_ROWS = 100   # the open claims show at most this many (the soonest due first)
OPEN = ("info", *Claim.TIMED, "fixed")


def _cards(mine, back):
    """What waits, one card per claim or per batch: [{"id", "batch" (or None), "mine": [claims], "c", "back"}]."""
    cards = {}
    for c in mine:
        key = ("batch", c.batch_id) if c.batch_id else ("claim", c.pk)
        cards.setdefault(key, {"id": f"{key[0]}{key[1]}", "batch": c.batch_id and c.batch, "mine": [], "c": c,
                               "back": back})["mine"].append(c)
    for card in cards.values():
        if len(card["mine"]) == 1:   # one left of a batch is approved like any other
            card["batch"] = None
    return list(cards.values())


def shows_for(user):
    """Whether this person sees the claims' tabs at all: whoever approves claims or follows the approvals."""
    return can(user, "claim.view") and (can(user, "claim.approve") or can(user, "approvals.view"))


def waiting_on(user):
    """The claims that wait for this person's approval, the soonest due first."""
    seen = claims.visible(user).filter(state="approve")
    return claims.waiting(user, seen.select_related("batch").order_by("deadline"))


def waiting_ids(user, show):
    """The cards of «مطلوب منك» (each card's `data-fresh-id`): of every kind, or of the kind `show`."""
    if not shows_for(user):
        return []
    mine = [c for c in waiting_on(user) if show in ("all", c.kind)]
    return [card["id"] for card in _cards(mine, show)]


def part(user, show):
    """{"mine": cards, "counts": {kind: how many wait}, "tabs": [(kind, label)], "kind": the open tab's claims or None},
    or None for someone who neither approves claims nor follows the approvals."""
    if not shows_for(user):
        return None
    seen = claims.visible(user)
    mine = waiting_on(user)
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
