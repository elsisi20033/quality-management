"""The branch's page «أوردرات العيش»: the coming orders with their quantities, changed or asked for until each one's
deadline."""
from django.contrib import messages
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from ..models import BreadOrder
from ..permissions import can, require
from .closing import close_due, locked_batch, write_lines
from .common import order_branches, settings
from .make_page import page_title
from .sheet import sheet
from .slots import coming
from .times import time_words


@require("bread_order.view", "bread_make.view", "bread_store.view")
def order_page(request):
    if not can(request.user, "bread_order.view"):
        return redirect("bakery_make")   # the bakery and the store: their page is the other one
    close_due()
    now, branches = timezone.now(), list(order_branches(request.user))
    chosen = request.GET.get("branch", "")
    branch = next((b for b in branches if str(b.pk) == chosen), branches[0] if branches else None)
    s = settings()
    found = sheet(coming(now), [branch]) if branch and s.enabled else []
    orders = [{**one, "row": one["rows"][0] if one["rows"] else None, "open": one["slot"].open(now),
               "left": (one["slot"].deadline_at - now).total_seconds()} for one in found]
    return render(request, "quality/bakery/order.html", {
        "s": s, "branches": branches, "branch": branch, "orders": orders, "today": timezone.localdate(),
        "make_title": page_title(request.user)})


def _quantities(request, cells, most):
    """`cells` with the quantities typed in the form, or None when one isn't a number up to `most`. Empty means none."""
    out = []
    for cell in cells:
        typed = request.POST.get(f"q_{cell['bread']}")
        if typed is None:   # a bread added to the list after the page was opened: as it was
            out.append(cell)
            continue
        typed = typed.strip() or "0"
        if not typed.isdecimal() or len(typed) > 9 or int(typed) > most:
            return None
        out.append({**cell, "quantity": int(typed)})
    return out


def _chosen_slot(request):
    """The order in the form, or None when it isn't one of the coming orders."""
    return next((slot for slot in coming(timezone.now()) if slot.key == request.POST.get("order")), None)


@transaction.atomic
def _save(request, slot, branch):
    """Write the branch's quantities. Returns what is wrong, or "" when it is saved."""
    late = f"أوردر {slot.label} اتقفل الساعة {time_words(slot.deadline_at)}، ومينفعش يتعدل."
    if not slot.open(timezone.now()):
        return late
    slot.batch = locked_batch(slot)
    if not slot.open(timezone.now()):   # closed while waiting for the lock
        return late
    row = sheet([slot], [branch])[0]["rows"][0]
    most = settings().most
    cells = _quantities(request, row["cells"], most)
    if cells is None:
        return f"الكمية لازم تكون رقم من \u20680\u2069 لحد \u2068{most}\u2069. متحفظش حاجة."
    order = row["order"] or BreadOrder(batch=slot.batch, branch=branch)
    order.saved_by, order.saved_at = request.user, timezone.now()
    order.save()
    write_lines(order, cells)
    return ""


@require_POST
@require("bread_order.edit")
def order_save(request):
    branch_id = request.POST.get("branch", "")
    branch = order_branches(request.user).filter(pk=branch_id).first() if branch_id.isdecimal() else None
    slot = _chosen_slot(request)
    if not settings().enabled:
        error = "أوردرات العيش مقفولة من الإعدادات."
    elif branch is None or slot is None:
        error = "الأوردر ده مش موجود."
    else:
        error = _save(request, slot, branch)
    if error:
        messages.error(request, error)
    else:
        messages.success(request, f"اتحفظ أوردر {slot.label} لفرع {branch.name}.")
    where = f"?branch={branch.pk}" if branch else ""
    return redirect(reverse("bakery") + where + (f"#{slot.key}" if slot else ""))
