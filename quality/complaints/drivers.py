"""«الطيارين» on the complaints dashboard: how many complaints each driver has. The name is typed by hand, so the same
name written in more than one way («أسامة» / «اسامه») is counted once."""
from collections import Counter

# letters people write in more than one way, brought to one form (only for comparing)
SAME_LETTERS = str.maketrans("أإآىة", "ااايه")


def name_key(name):
    """The name as it is compared: spaces and look-alike letters made the same."""
    return " ".join((name or "").split()).translate(SAME_LETTERS).casefold()


def one_spelling(names):
    """Each of these names once, with the spelling used most, in order."""
    found = {}
    for name in names:
        if name_key(name):
            found.setdefault(name_key(name), Counter())[" ".join(name.split())] += 1
    return sorted(spellings.most_common(1)[0][0] for spellings in found.values())


def driver_rows(qs, limit):
    """The drivers with the most complaints: [{name, n, cost, width}]. The name shown is the spelling used most."""
    found = {}
    for name, cost in qs.exclude(driver="").values_list("driver", "comp_cost"):
        key = name_key(name)
        if not key:
            continue
        row = found.setdefault(key, {"n": 0, "cost": 0, "names": Counter()})
        row["n"] += 1
        row["cost"] += cost or 0
        row["names"][" ".join(name.split())] += 1
    rows = sorted(found.values(), key=lambda r: (-r["n"], -r["cost"]))[:limit]
    top = rows[0]["n"] if rows else 0
    return [{"name": r["names"].most_common(1)[0][0], "n": r["n"], "cost": r["cost"],
             "width": round(r["n"] * 100 / top)} for r in rows]


def of_driver(qs, name):
    """The complaints of this driver, however the name was spelled."""
    key = name_key(name)
    spellings = [d for d in qs.exclude(driver="").order_by().values_list("driver", flat=True).distinct()
                 if name_key(d) == key]
    return qs.filter(driver__in=spellings)
