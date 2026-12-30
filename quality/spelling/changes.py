"""What a service changed, word by word. The service may only fix spelling: a change that adds or drops words, touches a
number, or puts a different word is refused here, whatever the service says."""
import difflib
import re

from .hiding import CODE

EDGES = "()[]«»\"'.,،؛:!؟?-+"
ALIKE = 0.5   # how much of the letters must stay for it to be the same word, corrected
_PLAIN = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ؤ": "و", "ئ": "ي", "ى": "ي", "ة": "ه"})
_MARKS = re.compile("[\u064b-\u0652\u0640]")   # the short vowels, and the long line inside a word


def plain(word):
    """The word without what people often leave out: hamzas, the dots of ة and ي, the short vowels."""
    return _MARKS.sub("", word).translate(_PLAIN)


def split(text):
    """The words and the spaces between them, in turn: word, space, word … (joined again, they are the text)."""
    return re.split(r"(\s+)", text)


def _digits(text):
    return re.findall(r"\d", text)


def _turns_over(old, new):
    """«بعد» ↔ «بعدم»: both are right words and the meaning is the opposite, so the person is asked."""
    return {plain(old).strip(EDGES), plain(new).strip(EDGES)} == {"بعد", "بعدم"}


def _spelling_only(old, new, keep):
    """Is `new` the same word as `old`, only spelled right?"""
    if not new or old == new or CODE.search(old + new) or _digits(old) != _digits(new):
        return False
    if any(word.strip(EDGES) in keep for word in old.split()):
        return False
    return difflib.SequenceMatcher(None, plain(old), plain(new), False).ratio() >= ALIKE


def _pairs(old, new):
    """(place of the first word, how many words, what they became) for each difference between two lists of words."""
    for kind, a, a_end, b, b_end in difflib.SequenceMatcher(None, old, new, False).get_opcodes():
        if kind != "replace":
            continue   # the same, or words added or dropped: not spelling
        if a_end - a == b_end - b:
            yield from ((a + i, 1, new[b + i]) for i in range(a_end - a))
        elif a_end - a <= 2 and b_end - b <= 2:   # «علطول» written as two words, or the other way
            yield a, a_end - a, " ".join(new[b:b_end])


def _where(words, wanted):
    """Where the words `wanted` stand in `words`, or None when they aren't there or are there twice."""
    n = len(wanted)
    found = [i for i in range(len(words) - n + 1) if [w.strip(EDGES) for w in words[i:i + n]] == wanted]
    return found[0] if n and len(found) == 1 else None


def compare(typed, corrected, ask, keep=(), minor=True):
    """(parts, changes, questions). `parts`: split(typed). A change or a question is {"at", "n", "to"}: `n` parts from
    the part number `at` become `to`. `minor`: with the hamzas and ة / ى too."""
    parts = split(typed)
    first = 1 if parts and not parts[0] else 0   # the text starts with a space
    words = [p for p in parts if p and not p.isspace()]
    place = lambda word: 2 * (word + first)
    changes, questions, asked = [], [], set()

    def question(at, n, to):
        old = " ".join(words[at:at + n])
        if plain(old) != plain(to) and _spelling_only(old, to, keep) and not asked & set(range(at, at + n)):
            asked.update(range(at, at + n))
            questions.append({"at": place(at), "n": 2 * n - 1, "to": to})

    for old, new in ask:
        old, new = old.split(), new.split()
        at = _where(words, [w.strip(EDGES) for w in old])
        # only what turns the meaning over is a question: services also list plain slips here
        if at is not None and len(old) == len(new) and any(_turns_over(o, n) for o, n in zip(old, new)):
            question(at, len(old), " ".join(new))
    for at, n, new in _pairs(words, corrected.split()):
        old = " ".join(words[at:at + n])
        if asked & set(range(at, at + n)) or not _spelling_only(old, new, keep):
            continue
        if n == 1 and _turns_over(old, new):
            question(at, 1, new)
        elif minor or plain(old) != plain(new):
            changes.append({"at": place(at), "n": 2 * n - 1, "to": new})
    return parts, changes, questions
