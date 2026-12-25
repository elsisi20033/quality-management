"""Deleting a report (to the trash), the trash page, restoring and deleting for good. The trash page also lists\nthe other things deleted (quality/deleted/); their buttons are in trash_records.py."""
from django.contrib import messages
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from .. import alerts, deleted, undo
from ..models import Evaluation, EvaluationChange, LinePhoto, Notification
from ..permissions import (
    can,
    managers_of,
    may_delete,
    require,
    scope_reports,
)
from .entry_form import _lock_state, _locked_text


def _eval_label(evaluation):
    # the date is a left-to-right isolate (non-breaking hyphens) so it isn't reversed inside Arabic text
    return f"{evaluation.branch.name} — \u2066{evaluation.date:%Y\u2011%m\u2011%d}\u2069"


def _what(evaluation):
    return evaluation.what


def _user_label(user):
    return (user.get_full_name() or user.first_name or user.username) if user else ""


def _log_status(evaluation, user, kind):
    pct = evaluation.totals()[2]
    EvaluationChange.objects.create(evaluation=evaluation, user=user, user_label=_user_label(user), created=False,
                                    old_percent=pct, new_percent=pct,
                                    details=[{"kind": kind, "section": "", "item": "", "old": None, "new": None}])


def _could_open(user, evaluation):
    """Could this person open the report (its type, its branch, before its approval)? The alert tells its score."""
    return scope_reports(user, Evaluation.all_objects.filter(pk=evaluation.pk)).exists()


def _trash_keepers(evaluation):
    """Active users who look after the trash and may open this report there."""
    users = User.objects.filter(is_active=True).select_related("profile")
    return [u for u in users if can(u, "trash.view") and _could_open(u, evaluation)]


def _tell_deleted(user, evaluation, text):
    """«تقرير اتمسح» to whoever its settings choose: those who look after the trash (with its link), the deleter's
    manager(s) in the organisation chart (just to know) and any job chosen."""
    codes = alerts.who("reports.deleted")
    keepers = {u.pk: u for u in _trash_keepers(evaluation) if u.pk != user.pk} if "keepers" in codes else {}
    others = {}
    if "bosses" in codes:
        others.update((u.pk, u) for u in managers_of(user))
    others.update((u.pk, u) for u in alerts.job_people(codes, evaluation.branch)
                  if _could_open(u, evaluation))
    others = [u for pk, u in others.items() if pk not in keepers and pk != user.pk]
    Notification.objects.bulk_create(
        [Notification(user=u, text=text[:300], url=reverse("trash"), kind="trash") for u in keepers.values()]
        + [Notification(user=u, text=text[:300], kind="trash") for u in others])


def evaluation_delete(request, pk):
    """Move a whole evaluation to the trash (the report type's «يمسح» box). A system admin is told and can
    restore it."""
    evaluation = get_object_or_404(scope_reports(request.user, Evaluation.objects.select_related("branch")), pk=pk)
    if not may_delete(request.user, evaluation):
        raise PermissionDenied
    if request.method != "POST":
        return redirect("detail", pk=pk)
    if _lock_state(request.user, evaluation) == "locked":   # deleting it would free the day for another report
        messages.error(request, _locked_text(evaluation))
        return redirect("detail", pk=pk)
    label = _eval_label(evaluation)
    with transaction.atomic():
        evaluation.deleted_at, evaluation.deleted_by = timezone.now(), request.user
        evaluation.deleted_by_label = _user_label(request.user)
        evaluation.save(update_fields=["deleted_at", "deleted_by", "deleted_by_label"])
        _log_status(evaluation, request.user, "deleted")
        pct = evaluation.totals()[2]
        text = alerts.text("reports.deleted", الاسم=_user_label(request.user), التقرير=_what(evaluation),
                           البيان=label, النسبة=pct)
        if text:
            _tell_deleted(request.user, evaluation, text)
    undo.deleted(request, f"اتمسح {_what(evaluation)} «{label}».", report=evaluation)
    return redirect(reverse("list") + ("" if evaluation.kind == "quality" else f"?report={evaluation.kind}"))


def _trashed(request, pk):
    return get_object_or_404(scope_reports(request.user, Evaluation.all_objects.select_related("branch")
                                           .filter(deleted_at__isnull=False)), pk=pk)


@require("trash.view")
def trash(request):
    rows = [(e, e.totals()[2]) for e in scope_reports(request.user, Evaluation.all_objects.filter(
        deleted_at__isnull=False))
        .select_related("branch", "created_by", "deleted_by").prefetch_related("lines").order_by("-deleted_at")]
    # everything else that was deleted (complaints, users, branches, suppliers …): quality/deleted/
    records = deleted.visible(request.user).defer("objects_data", "relinks")
    return render(request, "quality/trash.html", {"rows": rows, "records": records})


def bring_back(evaluation, user):
    """Take a report out of the trash. Returns "" when it came back, or why it can't."""
    if evaluation.clashes():
        when = ("في نفس الأسبوع" if evaluation.is_maintenance
                else "لنفس الشخص في نفس اليوم" if evaluation.is_visit
                else ("بالليل في نفس اليوم" if evaluation.night else "بالنهار في نفس اليوم")
                if evaluation.kind == "quality" else "في نفس اليوم")
        return (f"مينفعش يرجع: فيه {evaluation.kind_label} تاني لنفس الفرع {when} "
                f"({_eval_label(evaluation)}). امسح التاني أو غيّر تاريخه الأول.")
    with transaction.atomic():
        evaluation.deleted_at, evaluation.deleted_by, evaluation.deleted_by_label = None, None, ""
        evaluation.save(update_fields=["deleted_at", "deleted_by", "deleted_by_label"])
        _log_status(evaluation, user, "restored")
    return ""


@require("trash.edit")
def evaluation_restore(request, pk):
    evaluation = _trashed(request, pk)
    if request.method != "POST":
        return redirect("trash")
    error = bring_back(evaluation, request.user)
    if error:
        messages.error(request, error)
        return redirect("trash")
    messages.success(request, f"رجع {_what(evaluation)} «{_eval_label(evaluation)}».")
    return redirect("detail", pk=evaluation.pk)


@require("trash.delete")
def evaluation_purge(request, pk):
    """Delete a trashed evaluation for good (lines, notes and photo files go with it)."""
    evaluation = _trashed(request, pk)
    if request.method != "POST":
        return redirect("trash")
    label = _eval_label(evaluation)
    photos = LinePhoto.objects.filter(line__evaluation=evaluation).count()
    with deleted.for_good():   # deleted from the trash itself: nothing more is kept
        evaluation.delete()
    messages.success(request, f"اتمسح {_what(evaluation)} «{label}» نهائياً" + (f" ومعاه {photos} صورة." if photos else "."))
    return redirect("trash")
