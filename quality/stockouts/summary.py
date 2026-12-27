"""How many times and how long each product and each branch was out, from a list of stockouts."""


def _total(outs, name_of, now):
    """[{"name", "count", "seconds", "width"}], the longest first (`width`: the bar, against the longest)."""
    rows = {}
    for out in outs:
        row = rows.setdefault(name_of(out), {"name": name_of(out), "count": 0, "seconds": 0})
        row["count"] += 1
        row["seconds"] += out.seconds(now)
    rows = sorted(rows.values(), key=lambda row: (-row["seconds"], row["name"]))
    longest = rows[0]["seconds"] if rows else 0
    for row in rows:
        row["width"] = round(row["seconds"] * 100 / longest) if longest else 0
    return rows


def totals(outs, now):
    """{"products": …, "branches": …, "seconds": all of them together}. What is still out counts until `now`."""
    return {"products": _total(outs, lambda out: out.product_name, now),
            "branches": _total(outs, lambda out: out.branch.name, now),
            "seconds": sum(out.seconds(now) for out in outs)}
