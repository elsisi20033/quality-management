"""«البحث من أي صفحة»: one box, opened from the top bar, that finds a branch, a report, a complaint or a page.

Each kind is read through the same rule as its own page (allowed_branches, scope_reports, complaints' scoped …), so the
box never shows what the person couldn't open. The box is quick-search.js; without it, it is an ordinary page."""
import datetime
import re

from django.db.models import Q
from django.http import Http404
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from . import account_menu, main_menu
from .complaints import phone as phones
from .complaints.common import scoped
from .dates import day_of
from .general import current
from .models import Evaluation
from .permissions import allowed_branches, can, context, scope_reports

# letters people write for each other: whoever types one finds the others («الاسكندرية» finds «الإسكندرية»)
SAME = ["اأإآ", "هة", "يىئ", "وؤ"]
MARKS = re.compile("[\u064b-\u0652\u0640]")   # the vowel marks and the stretch
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
DAY = re.compile(r"(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{4}))?")


def pattern(word):
    """The word as a search pattern that ignores those differences."""
    def one(letter):
        return next((f"[{group}]" for group in SAME if letter in group), re.escape(letter))
    return "".join(one(letter) for letter in word)


def as_day(word):
    """The day a word means: «2026-12-25», «25/12» (the latest one that has passed) or «25/12/2025»; else None."""
    m = DAY.fullmatch(word)
    if not m:
        return day_of(word)
    today = timezone.localdate()
    try:
        day = datetime.date(int(m[3] or today.year), int(m[2]), int(m[1]))
        return day.replace(year=day.year - 1) if not m[3] and day > today else day
    except ValueError:   # 31/2
        return None


def split(text):
    """(the words, the day or None) of what was typed."""
    words, day = [], None
    for word in MARKS.sub("", text.translate(DIGITS)).split()[:6]:
        found = as_day(word)
        if found:
            day = found
        else:
            words.append(word)
    return words, day


def has(words, text):
    """Is every word somewhere in the text?"""
    text = MARKS.sub("", text)
    return all(re.search(pattern(w), text, re.I) for w in words)


def _pages(user, ctx, words):
    """The pages of the person's own menus and, for who has them, the settings inside «الإعدادات»."""
    from .hub.groups import visible_groups, visible_tools
    from .hub.search import entries
    found = [{"title": link["label"], "where": "", "url": link["url"], "words": link["title"]}
             for link in main_menu.links(ctx, user)]
    found += [{"title": p["label"], "where": g["title"], "url": p["url"], "words": ""}
              for g in account_menu.groups(ctx) for p in g["pages"]]
    if ctx["perm"]["settings"]:
        found += entries(user, visible_groups(user), visible_tools(user))
    # a page whose name has the words comes before one that only mentions them
    named = [p for p in found if has(words, p["title"])]
    return named + [p for p in found if p not in named and has(words, f'{p["title"]} {p["where"]} {p["words"]}')]


def _reports(user, words, day, most):
    reports = scope_reports(user, Evaluation.objects.select_related("branch"))
    for word in words:
        reports = reports.filter(branch__name__iregex=pattern(word))
    if day:
        reports = reports.filter(date=day)
    return list(reports.order_by("-date", "-pk")[:most])


def _complaints(user, words, day, most):
    if not (can(user, "complaint.view") or can(user, "complaint.edit")):
        return []
    rows = scoped(user)
    for word in words:
        q = Q(order_no=word)
        for field in ("customer", "details", "type", "branch__name"):
            q |= Q(**{f"{field}__iregex": pattern(word)})
        number = phones.search_q(word, phones.sees_phone(user))
        if number is not None:
            q |= number
        if word.isdecimal() and len(word) < 10:
            q |= Q(pk=int(word))
        rows = rows.filter(q)
    if day:
        rows = rows.filter(date=day)
    return list(rows.order_by("-date", "-pk")[:most])


def find(request, text):
    """{"pages", "branches", "reports", "complaints"} for what was typed, a few of each (search_rows)."""
    user, most = request.user, current().search_rows
    words, day = split(text)
    if not words and not day:
        return {}
    ctx = context(request)
    branches = [b for b in allowed_branches(user).filter(active=True) if words and not day and has(words, b.name)]
    # a branch opens its reports; its complaints for someone who sees no reports
    page = "list" if ctx["perm"]["reports"] else "complaints" if ctx["perm"]["complaint"]["view"] else ""
    return {"pages": _pages(user, ctx, words)[:most] if words and not day else [],
            "branches": [{"name": b.name, "url": f"{reverse(page)}?branch={b.pk}"} for b in branches[:most]] if page else [],
            "reports": _reports(user, words, day, most), "complaints": _complaints(user, words, day, most)}


def quick_search(request):
    """The page, or only the results when the box asks for them while the person types."""
    if not current().easy_search:
        raise Http404
    text = request.GET.get("q", "").strip()[:80]
    enough = len(text) > 1 or text.isdecimal()
    found = find(request, text) if enough else {}
    part = request.headers.get("X-Requested-With") == "fetch"
    return render(request, "quality/search/_results.html" if part else "quality/search/page.html",
                  {"q": text, "enough": enough, "found": found, "nothing": enough and not any(found.values())})
