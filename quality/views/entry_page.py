"""The «new report» page: shows the form, and saves it (online, or a draft uploaded later)."""
import datetime

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone

from .. import claims, hr
from ..general import current as general
from ..images import InvalidImage, shrink
from ..models import (
    Branch,
    SubmissionReceipt,
    any_report,
    is_night_time,
    items_for_type,
    rtype,
)
from ..permissions import own_branches, report_choices
from ..tracking import on_report_saved
from .entry_form import (
    _entry_context,
    _existing,
    _lock_state,
    _locked_text,
    _need_photo,
    _parse_date,
    _photos_by_item,
    parse_reading,
    reading_rating,
)
from .entry_save import (
    _entry_saved,
    _LockedMeanwhile,
    _night_clash_text,
    _posted_target,
    _save_entry,
    _taken,
    _taken_text,
)


def _entry_report(request, value):
    """The report this person fills in: the one asked for if they may, else their first one."""
    choices = report_choices(request.user)
    if not choices:
        raise PermissionDenied
    report = any_report(value)
    return report if report in choices and (value or report != "quality") else choices[0]


def entry(request):
    from ..complaints import complaints_instead
    if go := complaints_instead(request, "entry"):   # the «💬 الشكاوى» tab: the complaint form
        return go
    _entry_report(request, None)   # anyone who fills in no report at all: 403
    branches = list(own_branches(request.user, Branch.objects.filter(active=True)))

    if request.method == "POST":
        # sent by the page's script (online save or a draft uploaded later): answer in JSON
        as_json = request.headers.get("X-Entry-Sync") == "1"
        offline = request.POST.get("offline") == "1"
        client_id = (request.POST.get("client_id") or "")[:64]
        if client_id:
            done = SubmissionReceipt.objects.filter(client_id=client_id).select_related("evaluation").first()
            if done:   # already saved (e.g. the answer was lost on a weak connection): don't apply it twice
                return _entry_saved(request, done.evaluation, as_json, created=False, duplicate=True)
        report = _entry_report(request, request.POST.get("report") or "quality")
        branch = next((b for b in branches if str(b.pk) == request.POST.get("branch")), None)
        items = items_for_type(branch.type, report) if branch else []
        date = _parse_date(request.POST.get("date"))
        existing, night = _posted_target(request, branch, date, report)
        existing_photos = _photos_by_item(existing)
        delete_ids = {int(x) for x in request.POST.getlist("del_photo") if x.isdigit()}

        ratings, missing, no_note, item_notes, new_photos, errors = {}, [], [], {}, {}, []
        readings, typed = {}, {}
        need_photo = _need_photo(report)
        no_photo = []
        certs = hr.read_marks(request.POST, items)   # who has a health certificate, when the form had the names
        for item in items:
            by_names = certs is not None and certs.item_id == item.pk
            if by_names and certs.unmarked:
                missing.append(item)
                errors.append(f"«{item.name}»: فيه {len(certs.unmarked)} موظف من غير علامة.")
            elif by_names and certs.auto:
                ratings[item.pk] = certs.rating(item.rating)
            elif item.measured:   # a reading: the rating follows from the number, whatever the phone chose
                typed[item.pk] = request.POST.get(f"value_{item.pk}", "").strip()[:20]
                reading = parse_reading(typed[item.pk])
                if reading is None:
                    missing.append(item)
                else:
                    readings[item.pk] = reading
                    ratings[item.pk] = reading_rating(item, reading)
            else:
                value = request.POST.get(f"item_{item.pk}")
                if value in {str(v) for v in item.rating.values}:
                    ratings[item.pk] = int(value)
                else:
                    missing.append(item)
            item_notes[item.pk] = request.POST.get(f"note_{item.pk}", "").strip()
            problem = item.pk in ratings and item.rating.is_problem(ratings[item.pk])
            if problem and not item_notes[item.pk] and not rtype(report).checklist and not item.measured:
                no_note.append(item)   # a «problem» rating (e.g. 0/1 of 2, or 1 of 3) needs a written note

            uploads = request.FILES.getlist(f"photo_{item.pk}")
            kept = [p for p in existing_photos.get(item.pk, []) if p.pk not in delete_ids]
            if need_photo and problem and not kept and not uploads:
                no_photo.append(item)   # a quality problem needs at least one photo
            most = general().photos_item
            if len(kept) + len(uploads) > most:
                errors.append(f"«{item.name}»: أقصى عدد {most} صور للبند.")
                continue
            for up in uploads:
                try:
                    new_photos.setdefault(item.pk, []).append(shrink(up))
                except InvalidImage as exc:
                    errors.append(f"«{item.name}» — {up.name}: {exc}")

        # a fault the branch reported before the visit: the same problem, unless the supervisor says it is another one
        reported = claims.covering(branch, report, claims.visit_start(existing, date, request.POST), existing)
        claim_answers, claimed = claims.read_answers(request.POST, items, ratings, claims.by_item(reported, existing))

        if not branch:
            errors.insert(0, "اختار الفرع.")
        if not date:
            errors.insert(0, "اختار التاريخ.")
        elif date > timezone.localdate():
            errors.insert(0, "تاريخ التقرير مينفعش يكون بعد النهارده.")
        if branch and not items:
            errors.append(f"مفيش بنود {rtype(report).name} مربوطة بنوع «{branch.get_type_display()}».")
        bad_reading = [i for i in missing if i.measured and typed.get(i.pk)]
        if bad_reading:
            errors.append(f"«{bad_reading[0].name}»: اكتب القراءة رقم (مثلاً 4 أو ‎-18).")
        if missing:
            errors.append(f"فيه {len(missing)} بند من غير تقييم.")
        if no_note:
            errors.append(f"فيه {len(no_note)} بند تقييمه محتاج ملاحظة ومن غير ملاحظة، اكتب الملاحظة على كل بند منهم.")
            missing = missing + no_note
        if no_photo:
            errors.append(f"فيه {len(no_photo)} بند فيه خطأ ومن غير صورة، صوّر الخطأ في كل بند منهم.")
            missing = missing + [i for i in no_photo if i not in missing]
        if existing and report == "quality" and night != existing.night and existing.clashes(night=night):
            errors.insert(0, _night_clash_text(night))
        if branch and date and not existing and _taken(branch, date, report, request.user, night):
            errors.insert(0, _taken_text(branch, report))
        edit_reason = request.POST.get("edit_reason", "").strip()
        lock = _lock_state(request.user, existing)
        if lock == "locked":
            errors.insert(0, _locked_text(existing))
        elif lock == "reason" and not edit_reason:
            errors.insert(0, "الزيارة دي معتمدة: اكتب سبب التعديل بعد الاعتماد.")
        if errors:
            if as_json:
                return JsonResponse({"ok": False, "errors": errors, "missing": [i.pk for i in missing]}, status=422)
            for e in errors:
                messages.error(request, e)
            if new_photos or request.FILES:
                messages.info(request, "الصور اللي اخترتها ماتحفظتش، اختارها تاني بعد ما تصلّح الأخطاء.")
            return _entry_context(
                request, branches, items, selected=ratings, notes_by_item=item_notes, photos_by_item=existing_photos,
                readings=typed, claim_answers=claim_answers,
                branch_id=branch.pk if branch else None, date=request.POST.get("date", ""),
                notes=request.POST.get("notes", ""), existing=existing, missing=[i.pk for i in missing],
                report=report, night=request.POST.get("night") == "1" if "night_set" in request.POST else None,
            )

        try:
            evaluation, created = _save_entry(request, branch, date, items, ratings, item_notes, new_photos,
                                              delete_ids, client_id, offline, report,
                                              edit_reason if lock == "reason" else "", existing, night, readings, claimed,
                                              certs)
        except _LockedMeanwhile as locked:   # approved while this request was being checked
            if as_json:
                return JsonResponse({"ok": False, "errors": [_locked_text(locked.evaluation)], "missing": []},
                                    status=422)
            messages.error(request, _locked_text(locked.evaluation))
            return _entry_context(
                request, branches, items, selected=ratings, notes_by_item=item_notes, photos_by_item=existing_photos,
                readings=typed, claim_answers=claim_answers,
                branch_id=branch.pk, date=request.POST.get("date", ""), notes=request.POST.get("notes", ""),
                existing=locked.evaluation, missing=[], report=report,
                night=request.POST.get("night") == "1" if "night_set" in request.POST else None,
            )
        except IntegrityError:   # the same draft arrived twice at the same moment: the other one saved it
            done = SubmissionReceipt.objects.filter(client_id=client_id).select_related("evaluation").first()
            if not done:
                raise
            return _entry_saved(request, done.evaluation, as_json, created=False, duplicate=True)
        on_report_saved(request, evaluation, created)
        return _entry_saved(request, evaluation, as_json, created=created)

    # GET: optionally preload an existing evaluation for branch+date
    # (blank=1: an empty form for the phone to keep for offline use)
    blank = request.GET.get("blank") == "1"
    report = _entry_report(request, request.GET.get("report"))
    branch_id = request.GET.get("branch")
    date_str = request.GET.get("date") or datetime.date.today().isoformat()
    selected, item_notes, notes, existing, other, readings = {}, {}, "", None, None, {}
    branch = next((b for b in branches if str(b.pk) == branch_id), None)
    items = items_for_type(branch.type, report) if branch else []
    # a quality visit: the day's visit, or the night visit with night=1 (without it: by the time it is now)
    asked_night = {"1": True, "0": False}.get(request.GET.get("night")) if report == "quality" else None
    night = (is_night_time() if asked_night is None else asked_night) if report == "quality" else None
    if branch and _parse_date(date_str) and not blank:
        existing = _existing(branch, _parse_date(date_str), report, request.user, night)
        if report == "quality":   # the other visit of that day (by day / at night), to show it is there
            other = _existing(branch, _parse_date(date_str), report, request.user, not night)
        if not existing and _taken(branch, _parse_date(date_str), report, request.user, night):
            # a colleague's report they can't open: say so now, not after they fill it all in
            messages.error(request, _taken_text(branch, report))
            return redirect(f"{reverse('entry')}?report={report}&date={_parse_date(date_str).isoformat()}")
        if existing and _lock_state(request.user, existing) == "locked":
            messages.info(request, _locked_text(existing))
            return redirect("detail", pk=existing.pk)
        if existing:
            for l in existing.lines.all():
                selected[l.item_id] = l.rating
                item_notes[l.item_id] = l.note
                if l.value is not None:
                    readings[l.item_id] = f"{l.value.normalize():f}"
            notes = existing.notes
    return _entry_context(
        request, branches, items, selected=selected, notes_by_item=item_notes,
        photos_by_item=_photos_by_item(existing),
        branch_id=int(branch_id) if branch_id and branch_id.isdigit() else None,
        date=date_str, notes=notes, existing=existing, report=report, night=night, other=other,
        night_auto=asked_night is None and existing is None and other is None, readings=readings,
    )
