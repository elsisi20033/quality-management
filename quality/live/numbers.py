"""What changed while a page stayed open. The page sends the names of the lists it shows, and gets what is in each of them
now: `live.js` compares that with the rows on the screen.

A list is an element with `data-fresh="<name>"`, or `"<name>:<tab>"`, and each of its rows has `data-fresh-id`. To make
another list live: a function here that gives its rows' ids, and these two attributes in its template."""
from django.shortcuts import render
from django.views.decorators.http import require_GET

from ..permissions import can
from ..workflow import capa_todo

MOST_LISTS = 5             # no page shows more
MOST_NOTIFICATIONS = 100   # what the notifications page shows


def _todo(user, tab):
    """«مطلوب منك: إجراء تصحيحي», at the top of every page."""
    return [f"t{row['e'].pk}" for row in capa_todo(user)]


def _approvals(user, tab):
    """«مطلوب منك» on the «الاعتماد» page, in its open tab."""
    from ..approval.approvals_page import waiting_ids
    return waiting_ids(user, tab)


def _notifications(user, tab):
    return [f"n{pk}" for pk in user.notifications.values_list("pk", flat=True)[:MOST_NOTIFICATIONS]]


def _stockouts(user, tab):
    """«خلصان دلوقتي» on the page «لاست المنتجات»."""
    from ..stockouts.common import open_now
    return [f"s{pk}" for pk in open_now(user).values_list("pk", flat=True)] if can(user, "stockout.view") else []


def _stoppages(user, tab):
    """«واقف دلوقتي» on the page «توقف العمل»."""
    from ..stoppages.common import open_now
    return [f"p{pk}" for pk in open_now(user).values_list("pk", flat=True)]


LISTS = {"stoppages": _stoppages, "stockouts": _stockouts, "todo": _todo, "approvals": _approvals, "notifications": _notifications}


def answer(user, shown):
    """{"unread": the bell's number, "lists": {each of the lists `shown`: the ids of its rows now}}."""
    lists = {}
    for wanted in shown[:MOST_LISTS]:
        name, _, tab = wanted.partition(":")
        if name in LISTS:
            lists[wanted] = LISTS[name](user, tab)
    return {"unread": user.notifications.filter(read=False).count(), "lists": lists}


@require_GET
def todo_bar(request):
    """«مطلوب منك» alone, for a page that shows it again after something new came."""
    return render(request, "quality/_todo_bar.html")
