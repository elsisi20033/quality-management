"""The order of the jobs in the names' list, from «ترتيب الوظايف» in the settings: one group per line,
«اسم المجموعة: كلمة، كلمة». A job goes to the group with the longest word found in it, so «مساعد مدير» isn't a «مدير»."""
import re

LETTERS = str.maketrans("أإآةى", "اااهي")
THE_REST = "باقي الموظفين"


def _plain(text):
    """«م. شيف شرقي» and «م.شيف شرقى» are written the same way."""
    return re.sub(r"[\s.\-_/]+", "", text.translate(LETTERS))


def read_ranks(text):
    """[(the group's name, its words)] from the settings' lines."""
    groups = []
    for line in text.splitlines():
        name, _, words = line.partition(":")
        if name.strip():
            words = [_plain(w) for w in re.split("[،,]", words or name)]
            groups.append((name.strip(), [w for w in words if w]))
    return groups


def place_of(title, groups):
    """The place of a job's group in the list (after all of them when it is in none)."""
    title, best, place = _plain(title), 0, len(groups)
    for n, (_, words) in enumerate(groups):
        for word in words:
            if word in title and len(word) > best:
                best, place = len(word), n
    return place


def grouped(rows, text):
    """[(the group's name, its rows by name)] of rows that have `title` and `name`, in the settings' order."""
    groups = read_ranks(text)
    found = {}
    for row in sorted(rows, key=lambda r: (r.title, r.name)):
        found.setdefault(place_of(row.title, groups), []).append(row)
    return [(groups[n][0] if n < len(groups) else THE_REST, found[n]) for n in sorted(found)]
