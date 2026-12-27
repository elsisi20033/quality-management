"""The maintenance page: how many problems there are of each type, in every branch, and the problems themselves with the
type to pick for each."""
from django.shortcuts import render

from ..permissions import require
from .filters import UNSORTED, Filters
from .found import problems, types_for

MOST_ROWS = 200   # on one page; the rest show with a filter


def _tiles(found, types, filters):
    """The numbers at the top, one per type and one for what isn't sorted yet; each opens its own list."""
    tiles = [{"name": t.name, "value": str(t.pk), "count": sum(p.type == t for p in found)} for t in types]
    tiles.append({"name": "لسه متوجهتش", "value": UNSORTED, "count": sum(p.type is None for p in found)})
    for tile in tiles:
        tile["on"] = filters.type == tile["value"]
        tile["url"] = filters.query(type="" if tile["on"] else tile["value"])   # a second tap shows them all again
        tile["pdf"] = filters.query(type=tile["value"])
    return tiles


def by_branch(found, types):
    """A row per branch: how many problems of each type (in the order of `types`), not sorted, in all, and the oldest."""
    rows = {}
    for p in found:
        rows.setdefault(p.branch.pk, []).append(p)
    return [{"branch": ours[0].branch, "counts": [(t.name, sum(p.type == t for p in ours)) for t in types],
             "unsorted": sum(p.type is None for p in ours), "total": len(ours), "oldest": min(p.date for p in ours)}
            for ours in rows.values()]


@require("maint.view")
def maint(request):
    filters, everything = Filters(request.GET), problems(request.user)
    found = filters.in_scope(everything)
    types, rows = types_for(everything), filters.of_type(found)
    branches = {p.branch.pk: p.branch for p in everything}
    return render(request, "quality/maint/page.html", {
        "f": filters, "tiles": _tiles(found, types, filters), "types": types, "branches": branches.values(),
        "table": by_branch(found, types), "total": len(found), "rows": rows[:MOST_ROWS], "hidden": max(0, len(rows) - MOST_ROWS),
        "count": len(rows), "pdf": filters.query(), "all_url": filters.query(type="")})
