"""The buttons of «لاست المنتجات»: a product ran out, it is available again, and deleting one written by mistake."""
import datetime

from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models import Max
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.http import require_POST

from .. import undo
from ..models import MenuProduct, Stockout
from ..permissions import require
from .common import form_branches, settings, visible
from .ending import end_due, end_time
from .telling import tell_back, tell_out, until_words


def start_time(text, now, back_hours):
    """The moment written as «21:40» (now when it is empty). A time later than now is yesterday's: just after midnight,
    «23:40» means before it. None when it isn't a time, or is more than `back_hours` ago."""
    if not (text or "").strip():
        return now
    try:
        time = datetime.time.fromisoformat(text.strip())
    except ValueError:
        return None
    today = timezone.localtime(now).date()
    start = timezone.make_aware(datetime.datetime.combine(today, time.replace(tzinfo=None)))
    if start > now:
        start = timezone.make_aware(datetime.datetime.combine(today - datetime.timedelta(days=1),
                                                              time.replace(tzinfo=None)))
    return start if now - start <= datetime.timedelta(hours=back_hours) else None


def _open_one(branch, product, start, until, user):
    """Write that `product` is out in `branch`; None when it is written already. Two times never overlap: when the
    product was available after `start`, it counts from the moment it was last back."""
    last_back = Stockout.objects.filter(branch=branch, product=product).aggregate(at=Max("ended_at"))["at"]
    try:
        with transaction.atomic():
            return Stockout.objects.create(branch=branch, product=product, product_name=product.name,
                                           started_at=max(start, last_back or start), until=until,
                                           reported_by=user)
    except IntegrityError:   # the constraint «one_open_stockout»
        return None


def _change_end(branch, products, until):
    """These are out already: the last word said is how long. The ones whose end changed."""
    open_ones = Stockout.objects.filter(branch=branch, product__in=products, ended_at=None).exclude(until=until)
    names = list(open_ones.values_list("product_name", flat=True))
    open_ones.update(until=until)
    return names


@require_POST
@require("stockout.edit")
def stockout_report(request):
    s, now = settings(), timezone.now()
    if not s.enabled:
        messages.error(request, "التبليغ عن المنتجات الخلصانة مقفول من الإعدادات.")
        return redirect("stockouts")
    end_due(now)
    branch_id = request.POST.get("branch", "")
    branch = form_branches(request.user).filter(pk=branch_id).first() if branch_id.isdecimal() else None
    picked = [pk for pk in request.POST.getlist("product") if pk.isdecimal()]
    products = list(MenuProduct.objects.filter(active=True, pk__in=picked))
    start = start_time(request.POST.get("start"), now, s.back_hours)
    until = None
    if branch is None:
        error = "اختار الفرع."
    elif not products:
        error = "اختار المنتج اللي خلص."
    elif start is None:
        error = f"الوقت مش مظبوط. ينفع لحد {s.back_hours} ساعة فاتت."
    else:
        until, error = end_time(request.POST.get("ends", ""), request.POST.get("minutes", ""), branch, now)
    if error:
        messages.error(request, error)
        return redirect("stockouts")
    new = [out for out in (_open_one(branch, product, start, until, request.user) for product in products) if out]
    known = {out.product_id for out in new}
    already = [product for product in products if product.pk not in known]
    if new:
        tell_out(branch, new, request.user)
        messages.success(request, f"اتسجل في {branch.name}: خلص {'، '.join(out.product_name for out in new)}، {until_words(until)}.")
    if already:
        changed = _change_end(branch, already, until)
        end = f" وبقى {until_words(until)}" if changed else ""
        messages.warning(request, f"متسجل قبل كده إنه خلصان في {branch.name}: {'، '.join(p.name for p in already)}{end}.")
    return redirect("stockouts")


@require_POST
@require("stockout.edit")
def stockout_back(request, pk):
    """«اتوفر»: the time stops now. The second of two people pressing it changes nothing."""
    end_due()
    with transaction.atomic():
        out = get_object_or_404(visible(request.user).select_for_update(of=("self",)), pk=pk)
        was_open = out.ended_at is None
        if was_open:
            # a start a moment ahead of this server's clock never gives a time below zero
            out.ended_at, out.ended_by = max(timezone.now(), out.started_at), request.user
            out.save(update_fields=["ended_at", "ended_by"])
    if was_open:
        tell_back(out, request.user)
        messages.success(request, f"{out.product_name} اتوفر في {out.branch.name}.")
    else:
        messages.info(request, f"{out.product_name} متسجل قبل كده إنه اتوفر.")
    return redirect("stockouts")


@require_POST
@require("stockout.delete")
def stockout_delete(request, pk):
    out = get_object_or_404(visible(request.user), pk=pk)
    out.delete()
    undo.deleted(request, f"اتمسح تبليغ {out.product_name} في {out.branch.name}.")
    return redirect("stockouts")
