"""The buttons of «توقف العمل»: a place stopped, it works again, and changing or deleting what was written."""
from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .. import undo
from ..models import StoppageSettings
from ..permissions import require
from .common import may_open, visible
from .form import StoppageForm, this_minute
from .page import show_page
from .telling import tell_ended, tell_started

WRITES = ("stoppage.edit", "stoppage_centre.edit")


def _lock():
    """One stoppage is saved at a time, so two people never write the same one twice. Returns the settings."""
    return StoppageSettings.objects.select_for_update().get(pk=StoppageSettings.get().pk)


@require_POST
@require(*WRITES)
def stoppage_add(request):
    with transaction.atomic():
        settings = _lock()
        if not settings.enabled:
            messages.error(request, "تسجيل التوقف مقفول من الإعدادات.")
            return redirect("stoppages")
        form = StoppageForm(request.POST, user=request.user, settings=settings)
        saved = form.is_valid()
        if saved:
            form.instance.created_by = request.user
            if form.instance.ended_at:
                form.instance.ended_by = request.user
            stoppage = form.save()
    if not saved:
        # the same page with what they wrote and what is wrong; who only writes and doesn't read gets the form alone
        return show_page(request, form) if may_open(request.user) else _form_page(request, form)
    if stoppage.ended_at is None:
        tell_started(stoppage, request.user)
    messages.success(request, f"اتسجل توقف {stoppage.place}.")
    return redirect("stoppages")


def _form_page(request, form):
    return render(request, "quality/stoppages/edit.html", {"form": form})


@require(*WRITES)
def stoppage_edit(request, pk):
    """Changing the place, the times, the reason or the details."""
    with transaction.atomic():
        settings = _lock()
        stoppage = get_object_or_404(visible(request.user, "edit"), pk=pk)
        was_open = stoppage.ended_at is None
        form = StoppageForm(request.POST or None, instance=stoppage, user=request.user, settings=settings)
        saved = form.is_valid()
        if saved:
            closed_now = was_open and stoppage.ended_at is not None
            if closed_now:
                stoppage.ended_by = request.user
            elif stoppage.ended_at is None:
                stoppage.ended_by = None
            form.save()
    if not saved:
        return _form_page(request, form)
    if closed_now:
        tell_ended(stoppage, request.user)
    messages.success(request, f"اتحفظ توقف {stoppage.place}.")
    return redirect("stoppages")


@require_POST
@require(*WRITES)
def stoppage_back(request, pk):
    """«رجع يشتغل»: the time stops now. The second of two people pressing it changes nothing."""
    with transaction.atomic():
        settings = _lock()
        stoppage = get_object_or_404(visible(request.user, "edit"), pk=pk)
        if stoppage.ended_at:
            messages.info(request, f"{stoppage.place} متسجل قبل كده إنه رجع يشتغل.")
            return redirect("stoppages")
        if settings.need_reason and not stoppage.reason_name:
            messages.warning(request, "اكتب السبب ووقت الرجوع علشان التوقف يتقفل.")
            return redirect("stoppage_edit", pk=pk)
        stoppage.ended_at, stoppage.ended_by = max(this_minute(), stoppage.started_at), request.user
        stoppage.save(update_fields=["ended_at", "ended_by"])
    tell_ended(stoppage, request.user)
    messages.success(request, f"{stoppage.place} رجع يشتغل.")
    return redirect("stoppages")


@require_POST
@require("stoppage.delete", "stoppage_centre.delete")
def stoppage_delete(request, pk):
    stoppage = get_object_or_404(visible(request.user, "delete"), pk=pk)
    place = stoppage.place
    stoppage.delete()
    undo.deleted(request, f"اتمسح توقف {place}.")
    return redirect("stoppages")
