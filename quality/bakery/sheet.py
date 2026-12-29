"""The quantities of some orders, by branch and bread. An open order shows what the branch saved, or the fixed schedule
where it saved nothing; a closed one shows exactly what the bakery was told."""
from ..models import BreadOrder, BreadStanding, BreadType


def breads_of(bakery_round, breads):
    """The breads of this order: the ones in its groups, or all of them when it has none. A bread without a group (its group
    was deleted) is in every order, so it isn't lost."""
    groups = {group.pk for group in bakery_round.groups.all()}
    return [bread for bread in breads if not groups or bread.group_id is None or bread.group_id in groups]


def _columns(slot, orders, breads):
    """[(key, name, unit, group)]: the breads now, or the ones that were in a closed order (perhaps renamed or deleted
    since, and without their group)."""
    if not slot.closed:
        return [(bread.pk, bread.name, bread.unit, bread.group.name if bread.group else "")
                for bread in breads_of(slot.round, breads)]
    columns = {}
    for order in orders:
        for line in order.lines.all():
            columns.setdefault(line.bread_name, (line.bread_name, line.bread_name, line.unit, ""))
    return list(columns.values())


def _cell(slot, column, branch, order, standing):
    """One bread of one branch: {"bread", "name", "unit", "group", "quantity", "standing", "changed"}."""
    key, name, unit, group = column
    lines = order.lines.all() if order else []
    line = next((x for x in lines if (x.bread_name if slot.closed else x.bread_id) == key), None)
    if slot.closed:
        usual = line.standing if line else 0
        quantity = line.quantity if line else 0
    else:
        usual = standing.get((slot.round.pk, branch.pk, key, slot.day.weekday()), 0) if slot.fixed else 0
        quantity = line.quantity if line else usual
    return {"bread": key, "name": name, "unit": unit, "group": group, "quantity": quantity, "standing": usual,
            "changed": bool(usual) and quantity != usual}


def sheet(slots, branches):
    """[{"slot", "rows": [{"branch", "order", "cells", "any"}], "totals": [{"name", "unit", "quantity"}], "any"}], in the
    order of `slots`. A closed order shows the branches that were in it; `any`: something is asked for."""
    branches, breads = list(branches), list(BreadType.objects.filter(active=True).select_related("group"))
    mine = {branch.pk for branch in branches}
    orders = {}   # batch → branch → its order
    for order in (BreadOrder.objects.filter(batch__in=[s.batch.pk for s in slots if s.batch], branch__in=mine)
                  .select_related("branch", "saved_by").prefetch_related("lines").order_by("branch__order", "branch__name")):
        orders.setdefault(order.batch_id, {})[order.branch_id] = order
    standing = {(x.round_id, x.branch_id, x.bread_id, x.weekday): x.quantity
                for x in BreadStanding.objects.filter(round__in=[s.round.pk for s in slots if s.fixed],
                                                      weekday__in={s.day.weekday() for s in slots})}
    out = []
    for slot in slots:
        its = orders.get(slot.batch.pk, {}) if slot.batch else {}
        columns = _columns(slot, its.values(), breads)
        shown = [order.branch for order in its.values()] if slot.closed else branches
        rows = []
        for branch in shown:
            cells = [_cell(slot, column, branch, its.get(branch.pk), standing) for column in columns]
            rows.append({"branch": branch, "order": its.get(branch.pk), "cells": cells,
                         "any": any(cell["quantity"] for cell in cells)})
        totals = [{"name": name, "unit": unit, "quantity": sum(row["cells"][place]["quantity"] for row in rows)}
                  for place, (_, name, unit, _) in enumerate(columns)]
        out.append({"slot": slot, "rows": rows, "totals": totals, "any": any(t["quantity"] for t in totals)})
    return out
