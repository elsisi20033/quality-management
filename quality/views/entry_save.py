"""Saving a report: its ratings, notes, readings and photos, what to answer the phone, and the history of what
changed."""
from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models import Count
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone

from .. import claims, hr, workflow
from ..insights import goal_text
from ..models import (
    Branch,
    Evaluation,
    EvaluationChange,
    EvaluationLine,
    LinePhoto,
    SubmissionReceipt,
    is_night_time,
    rtype,
)
from ..spelling import first_typed
from ..tracking import parse_point
from .entry_form import _existing, _lock_state


class _LockedMeanwhile(Exception):
    def __init__(self, evaluation):
        super().__init__()
        self.evaluation = evaluation


def _save_entry(request, branch, date, items, ratings, item_notes, new_photos, delete_ids, client_id, offline,
                report="quality", edit_reason="", existing=None, night=None, readings=None, claimed=None,
                certs=None):
    readings, claimed = readings or {}, claimed or {}   # claimed: {item id: the claim it is the same problem as}
    with transaction.atomic():
        # a maintenance report saved again in the same week updates that week's report (its date stays)
        evaluation = existing
        if evaluation is not None:
            # the lock was checked before the photos were processed: the report may have been approved since, so
            # hold the row and check again on what is really there now
            evaluation = Evaluation.objects.select_for_update().get(pk=evaluation.pk)
            lock = _lock_state(request.user, evaluation)
            edit_reason = request.POST.get("edit_reason", "").strip() if lock == "reason" else ""
            if lock == "locked" or (lock == "reason" and not edit_reason):
                raise _LockedMeanwhile(evaluation)
        created = evaluation is None
        if created:
            # two people saving at the same moment: one at a time per branch, and the second finds the first's report
            Branch.objects.select_for_update().get(pk=branch.pk)
            if _taken(branch, date, report, request.user, night):
                raise IntegrityError("this report was already made for this branch and period")
            evaluation = Evaluation.objects.create(branch=branch, date=date, kind=report, created_by=request.user,
                                                   night=bool(night))
        before = _snapshot(evaluation)
        evaluation.percent_before = None if created else before["percent"]   # for _entry_saved
        previous = "" if created else evaluation.status
        evaluation.notes = request.POST.get("notes", "").strip()
        evaluation.typed_notes = first_typed(evaluation.typed_notes, request.POST.get("typed_notes"), evaluation.notes)
        if night is not None:
            evaluation.night = night
        if created:
            evaluation.created_by = request.user
        evaluation.updated_by = request.user
        evaluation.save()

        lines = {l.item_id: l for l in evaluation.lines.all()}
        for item in items:
            line = lines.get(item.pk) or EvaluationLine(evaluation=evaluation, item=item)
            line.section, line.item_name, line.max_score = item.section, item.name, item.max_score
            r = ratings[item.pk]
            line.rating, line.note, line.out_of = r, item_notes[item.pk], item.rating.top
            line.typed_note = first_typed(line.typed_note, request.POST.get(f"typed_note_{item.pk}"), line.note)
            line.label, line.problem = item.rating.label(r), item.rating.is_problem(r)
            line.value = readings.get(item.pk) if item.measured else None
            line.min_value, line.max_value = (item.min_value, item.max_value) if item.measured else (None, None)
            line.unit = item.unit if item.measured else ""
            line.critical = item.critical
            # who it counts on: the branch, the item's department, or maintenance for a fault reported before
            claims.mark_line(line, item, claimed.get(item.pk))
            # a critical item at 0: told once (again if it was fixed and fell back to 0)
            if not (item.critical and r == 0):
                line.critical_sent = False
            line.save()
            if certs is not None and certs.item_id == item.pk:
                hr.save_marks(line, certs)
            for content, original in new_photos.get(item.pk, []):
                LinePhoto.objects.create(line=line, image=content, size_bytes=content.size,
                                         original_bytes=original)
        # drop lines of items that are still active but no longer apply to this branch type;
        # lines of deleted (inactive) items stay so old evaluations keep their history and score
        evaluation.lines.filter(item__active=True).exclude(item_id__in=[i.pk for i in items]).delete()
        LinePhoto.objects.filter(pk__in=delete_ids, line__evaluation=evaluation).delete()
        _record_change(evaluation, request.user, created, before, edit_reason)
        workflow.after_save(evaluation, request.user, created, previous)
        workflow.critical_alert(evaluation, request.user)
        if client_id:
            SubmissionReceipt.objects.create(client_id=client_id, evaluation=evaluation, user=request.user,
                                             offline=offline)
    return evaluation, created


def _posted_target(request, branch, date, report):
    """The live report a save would update, and for a quality visit whether it is to be a night visit (else None).

    A branch can have two quality visits a day: one by day and one at night. The «night visit» box says which:
    as ticked on the form; without the box (an older offline copy of the form, the API) a new visit is marked by
    the time it was made (the phone's clock when it has one), and an edit keeps it. The form also sends the visit
    it opened (`evaluation`), so ticking or unticking the box on it moves that visit instead of saving another."""
    if report != "quality":
        return _existing(branch, date, report, request.user), None
    if "night_set" in request.POST:
        night = request.POST.get("night") == "1"
    else:
        point = parse_point(request.POST)
        night = is_night_time(point["at"] if point else None)
    pk = request.POST.get("evaluation", "")
    if pk.isdigit() and branch and date:
        opened = Evaluation.objects.filter(pk=pk, branch=branch, date=date, kind="quality").first()
        if opened:
            return opened, night
    existing = _existing(branch, date, report, request.user, night)
    if existing is None and "night_set" not in request.POST:
        # no box: the day's only visit is updated as before, keeping its mark
        existing = _existing(branch, date, report, request.user)
        if existing is not None:
            night = existing.night
    return existing, night


def _taken(branch, date, report, user, night=None):
    """Whether a new report here would be the second one of its day / week (see Evaluation.clashes)."""
    return Evaluation(branch=branch, date=date, kind=report, created_by=user, night=bool(night)).clashes() is not None


def _taken_text(branch, report):
    """Says it was made, but not by whom or what's in it: a colleague's report may be hidden from this person."""
    rt = rtype(report)
    when, limit = ("في الأسبوع ده", "الأسبوع") if rt.weekly else ("في اليوم ده", "اليوم")
    return f"«{rt.name}» اتعمل قبل كده لفرع «{branch.name}» {when}، وبيتعمل مرة واحدة بس في {limit}."


def _night_clash_text(night):
    return ("فيه زيارة ليلية تانية محفوظة للفرع ده في اليوم ده (كل فرع له زيارة نهارية وزيارة ليلية بس في اليوم)."
            if night else
            "فيه زيارة نهارية تانية محفوظة للفرع ده في اليوم ده (كل فرع له زيارة نهارية وزيارة ليلية بس في اليوم).")


def _entry_saved(request, evaluation, as_json, created, duplicate=False):
    if duplicate:
        text = "التقييم ده اتحفظ قبل كده."
    elif evaluation.kind not in ("quality", "maintenance", "visit"):
        rt = evaluation.rtype
        text = (f"تم حفظ «{rt.name}»." if created else
                f"تم تحديث «{rt.name}» بتاع الفرع ده للأسبوع ده." if rt.weekly else
                f"تم تحديث «{rt.name}» بتاعك للفرع ده في اليوم ده." if rt.per_person else
                f"تم تحديث «{rt.name}» موجود لنفس الفرع والتاريخ.")
    elif evaluation.is_maintenance:
        text = "تم حفظ تقرير الصيانة." if created else "تم تحديث تقرير الصيانة بتاع الفرع ده للأسبوع ده."
    elif evaluation.is_visit:
        text = "تم حفظ الزيارة." if created else "تم تحديث زيارتك للفرع ده في اليوم ده."
    else:
        text = "تم حفظ التقييم." if created else "تم تحديث تقييم موجود لنفس الفرع والتاريخ."
    url = reverse("detail", args=[evaluation.pk])
    goal = "" if duplicate else goal_text(evaluation, evaluation.percent_before)
    if goal:
        text = f"{text} {goal}"
    if as_json:
        if request.POST.get("offline") != "1":   # shown on the detail page the script opens next
            messages.success(request, text, extra_tags="goal" if goal else "")
        return JsonResponse({"ok": True, "id": evaluation.pk, "url": url, "created": created,
                             "duplicate": duplicate, "branch": evaluation.branch.name,
                             "date": evaluation.date.isoformat()})
    messages.success(request, text, extra_tags="goal" if goal else "")
    return redirect(url)


def _snapshot(evaluation):
    """State of an evaluation used to diff edits: general notes + per-line rating/note/photo count."""
    lines = {}
    for l in evaluation.lines.annotate(n_photos=Count("photos")):
        lines[l.item_id or f"x{l.pk}"] = {"section": l.section, "item": l.item_name, "rating": l.rating,
                                          "note": l.note, "photos": l.n_photos,
                                          "claim": l.claimed_at and f"{timezone.localtime(l.claimed_at):%Y-%m-%d}"}
    return {"notes": evaluation.notes, "night": evaluation.night, "lines": lines, "percent": evaluation.totals()[2],
            "certs": hr.marks_of(evaluation)}


def _diff(before, after):
    out = []
    if before.get("night", False) != after.get("night", False):
        out.append({"kind": "night", "section": "", "item": "", "old": before.get("night", False),
                    "new": after.get("night", False)})
    if before["notes"] != after["notes"]:
        out.append({"kind": "notes", "section": "", "item": "", "old": before["notes"], "new": after["notes"]})
    old, new = before["lines"], after["lines"]
    for key, n in new.items():
        o = old.get(key)
        base = {"section": n["section"], "item": n["item"]}
        if o is None:
            out.append({**base, "kind": "item_added", "old": None, "new": n["rating"]})
            continue
        if o["rating"] != n["rating"]:
            out.append({**base, "kind": "rating", "old": o["rating"], "new": n["rating"]})
        if o["note"] != n["note"]:
            out.append({**base, "kind": "note", "old": o["note"], "new": n["note"]})
        if n["claim"] != o["claim"]:   # moved to maintenance («البلاغات»), or back to the branch
            out.append({**base, "kind": "claim", "old": o["claim"], "new": n["claim"]})
        if n["photos"] > o["photos"]:
            out.append({**base, "kind": "photos_added", "old": o["photos"], "new": n["photos"]})
        elif n["photos"] < o["photos"]:
            out.append({**base, "kind": "photos_removed", "old": o["photos"], "new": n["photos"]})
    for key, (item, name, mark) in after["certs"].items():   # an employee's health certificate (quality/hr/)
        was = before["certs"].get(key, (item, name, None))[2]
        if was != mark:
            out.append({"section": item, "item": name, "kind": "cert", "old": was, "new": mark})
    for key, o in old.items():
        if key not in new:
            out.append({"section": o["section"], "item": o["item"], "kind": "item_removed",
                        "old": o["rating"], "new": None})
    return out


def _record_change(evaluation, user, created, before, reason=""):
    """Footprint of one save. A brand-new evaluation is logged as 'created' (no per-item diff);
    an edit is logged only if something actually changed (with the reason, for an approved visit)."""
    details = [] if created else _diff(before, _snapshot(evaluation))
    if details and reason:
        details.insert(0, {"kind": "reason", "section": "", "item": "", "old": None, "new": reason})
    if created or details:
        EvaluationChange.objects.create(
            evaluation=evaluation, user=user, created=created, details=details,
            old_percent=None if created else before["percent"], new_percent=evaluation.totals()[2],
            user_label=user.get_full_name() or user.first_name or user.username)
