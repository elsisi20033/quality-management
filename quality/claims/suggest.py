"""The items suggested for a claim («الأقرب لكلام البلاغ»), so the quality team rarely has to search the whole list.

Two things make an item likely: its words are in what the branch wrote, and it was chosen for an earlier claim written
with the same words. Words are compared by their root (`root`), because the same thing is written in many ways:
«تلاجة», «الثلاجات». It only suggests: the quality team chooses."""
import math
import re
from collections import Counter

from ..models import Claim

NONE = "none"        # «مفيش بند متأثر», as the form sends it
LAST_CLAIMS = 300    # how many of the latest decided claims are looked at: only to keep the page quick

SAME_LETTERS = str.maketrans("أإآىةثؤئ", "ااايهتوي")
WEAK = str.maketrans("", "", "او")   # come and go between one form of a word and another («بلاعة», «بالوعات»)
MARKS = re.compile("[\u064b-\u0652\u0640]")   # the vowel marks and the stretch
# words that are in nearly every item or claim, so they say nothing (written as SAME_LETTERS leaves them)
COMMON = set("هل يتم تم من في علي عن مع او اي بدون بحاله جيده الالتزام بشكل ما الي ذلك تعمل بكفاءه لا كل غير بها به ده دي "
             "وجود يوجد توجد متل بين كافيه عدم".split())


def root(word):
    """The part of a word that stays the same however it is written: no «ال», no plural ending, no «ا» or «و»."""
    if word in COMMON:
        return ""
    word = re.sub("^((و|ب|ل)?ال(?!وع)|لل)", "", word)   # «بالوعة» has no «ال»
    word = re.sub("(ات|ها|يه|ين|ه)$", "", word).translate(WEAK)
    return word if len(word) > 1 else ""


def roots(text):
    """The roots of the words in `text`."""
    letters = MARKS.sub("", text).translate(SAME_LETTERS)
    return {root(word) for word in re.findall("[\u0621-\u064a]+|[a-zA-Z]+", letters)} - {""}


def _text(claim):
    return f"{claim.equipment} {claim.problem}"


def _decided(claim):
    """The latest claims of the same kind the quality team decided: [(their roots, the ids of their items)]."""
    earlier = (Claim.objects.filter(kind=claim.kind).exclude(charge="").exclude(pk=claim.pk)
               .order_by("-charged_at").select_related("item").prefetch_related("more_items")[:LAST_CLAIMS])
    return [(roots(_text(c)), [i.pk for i in c.items] or [NONE]) for c in earlier]


def rank(text, items, earlier):
    """The likely ids, best first. `text`: the claim's words; `items`: {id: its roots}; `earlier`: as `_decided` gives them."""
    said = roots(text)
    seen = Counter(word for words in [*items.values(), *(words for words, _ in earlier)] for word in words)

    def alike(words):
        """How much `words` share with the claim: a rare word («بالوعة») counts more than a frequent one."""
        return sum(math.log(1 + len(items) / seen[word]) for word in words & said)

    points = Counter({pk: alike(words) for pk, words in items.items()})
    closest = Counter()   # of an item's earlier claims only the closest counts, or the items with many would always win
    for words, chosen in earlier:
        for pk in chosen:
            if pk == NONE or pk in items:
                closest[pk] = max(closest[pk], alike(words))
    return [pk for pk, n in (points + closest).most_common() if n > 0]


def suggest(claim, items, most):
    """Up to `most` ids of `items` the claim is probably about, best first; NONE among them when claims like it were
    decided to affect no item."""
    if not most:
        return []
    known = {i.pk: roots(f"{i.name} {i.short_name}") for i in items}
    return rank(_text(claim), known, _decided(claim))[:most]
