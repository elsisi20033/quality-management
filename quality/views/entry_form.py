"""What the «new report» page needs: reading the date and readings, the photo and lock rules, the month / week cards
and the report already saved for that branch and day."""
import datetime
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode

from django.db.models import Count, Max
from django.shortcuts import render
from django.utils import timezone

from ..dates import day_of
from .. import claims, previous, workflow
from ..complaints.visits import visit_complaints
from ..general import current as general
from ..models import (
    Evaluation,
    ItemScope,
    LinePhoto,
    Scales,
    is_night_time,
    report_types,
    rtype,
    week_start,
)
from ..permissions import report_choices


def _parse_date(value):
    return day_of(value)


def _grouped(items):
    """Group by section, sections in order of first appearance. Not only consecutive runs: an item added later
    to an existing section still lands in that section instead of opening a second group with the same name."""
    groups = {}
    for i in items:
        groups.setdefault(i.section or "", []).append(i)
    return [(section or "بدون قسم", group) for section, group in groups.items()]




_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫،,−", "01234567890123456789...-")


def parse_reading(raw):
    """A reading typed on the phone («‎-18», «٤٫٥», «4,5») → Decimal (2 places), or None."""
    raw = (raw or "").strip().translate(_DIGITS).replace(" ", "").replace("\u200e", "").replace("\u200f", "")
    try:
        value = Decimal(raw).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None
    return value if value.is_finite() and abs(value) < 1_000_000 else None


def reading_rating(item, value):
    """The rating a reading gets: inside the item's range = its top rating, outside = its lowest."""
    return item.rating.top if item.in_range(value) else min(item.rating.values)


def _branches_doing(branches, report):
    """The branches to choose from: a report added in the settings lists only those whose type has items in it (the
    bakery's checklist: the bakery alone). All of them while it has no items yet, and for the app's own reports."""
    if rtype(report).builtin:
        return branches
    types = set(ItemScope.objects.filter(item__kind=report, item__active=True).values_list("location_type", flat=True))
    return [b for b in branches if b.type in types] or branches


def _entry_context(request, branches, items, *, selected, notes_by_item, photos_by_item, branch_id, date, notes,
                   existing=None, missing=(), report="quality", night=None, other=None, night_auto=False,
                   readings=None, claim_answers=None):
    branch = next((b for b in branches if b.pk == branch_id), None)
    today = timezone.localdate()
    week = week_start(_parse_date(date) or today)
    rt = rtype(report)
    if rt.weekly:
        cards = _week_cards(branches, week, report)
    elif rt.per_person:
        cards = _month_cards(branches, kind=report, by=request.user)
    else:
        cards = _month_cards(branches, kind=report)
    tabs = report_choices(request.user)
    if night is None:
        night = existing.night if existing else is_night_time()
    return render(request, "quality/entry.html", {
        "branches": branches, "branch": branch, "sections": _grouped(items), "selected": selected,
        "report": report, "report_label": rt.name, "rt": rt,
        "tabs": tabs, "tab_types": [report_types()[k] for k in tabs],   # one alone isn't shown, unless with the complaints tab
        "legends": [] if rt.checklist else _legends(items, report),
        "tab_base": urlencode([(k, v) for k, v in (("branch", branch_id or ""), ("date", date)) if v]),
        "week_from": week, "week_to": week + datetime.timedelta(days=6),
        "month_cards": cards,
        "month_label": _month_label(today),
        "item_notes": notes_by_item, "item_photos": photos_by_item, "max_photos": general().photos_item,
        "readings": readings or {},
        "branch_id": branch_id, "date": date, "notes": notes, "existing": existing, "missing": set(missing),
        # the «night visit» box (quality visits): as saved, or ticked by itself in the night hours for a new one
        "night": night,
        "night_auto": night_auto,   # nothing saved that day yet: the phone's clock may tick the box
        "other": other,             # the day's other quality visit (by day / at night), if saved
        "need_reason": _lock_state(request.user, existing) == "reason",
        "need_photo": _need_photo(report),
        "today_plan": today_plan(request.user),
        # each item's rating, note and photos in the last report, and its ready notes (quality/previous/)
        "beside": previous.beside(request.user, branch, items, report, _parse_date(date),
                                  night and report == "quality", existing.pk if existing else None),
        # the branch's recent complaints, and the items they are about (complaints/visits.py)
        **(visit_complaints(request.user, branch, _parse_date(date) or today) if report == "quality" else {}),
        # the faults the branch reported before the visit, and whether each problem is one of them (quality/claims/)
        **claims.visit_claims(branch, report, _parse_date(date), existing, request.POST, claim_answers),
    })


def today_plan(user):
    from ..plans import today_plan as plan
    return plan(user)


def _legends(items, report):
    """The rating scales used on this form (the report's default when there are no items yet), for the legend."""
    out = {}
    for item in items:
        out.setdefault(item.rating.pk or item.rating.name, item.rating)
    return list(out.values()) or [Scales().default(report)]


def _need_photo(report):
    """A «problem» rating needs a photo when the report goes through approval and its settings ask for it."""
    pol = workflow.policy(report)
    return pol.enabled and pol.require_photo


def _lock_state(user, evaluation):
    """'' = free to edit; 'locked' = an approved quality visit this user may not change;
    'reason' = a quality manager changing an approved visit: they write why."""
    if not evaluation or not evaluation.locked:
        return ""
    if not workflow.may_approve(user, evaluation):
        return "locked"
    # whoever approved it may still correct it; anyone else (or after an automatic approval) writes why
    return "" if evaluation.approved_by_id == user.pk and not evaluation.auto_approved else "reason"


def _locked_text(evaluation):
    return (f"الزيارة دي اتعمدت ({evaluation.status_label}) ومقفولة. "
            f"مدير الجودة بس يقدر يعدّل فيها، أو يرجّعها للمشرف.")


AR_MONTHS = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
             "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]


def _month_label(day):
    return f"{AR_MONTHS[day.month - 1]} {day.year}"


def _month_cards(branches, kind="quality", by=None):
    """Evaluations per branch in the current month (only the branches this user can evaluate);
    for branch visits, only this person's own."""
    today = timezone.localdate()
    start = today.replace(day=1)
    qs = Evaluation.objects.filter(branch__in=branches, kind=kind, date__gte=start, date__lte=today)
    if by is not None:
        qs = qs.filter(created_by=by)
    stats = {row["branch_id"]: row for row in qs.values("branch_id").annotate(n=Count("id"), last=Max("date"))}
    return [{"branch": b, "count": stats.get(b.pk, {}).get("n", 0), "last": stats.get(b.pk, {}).get("last")}
            for b in branches]


def _week_cards(branches, week, kind="maintenance"):
    """Which branches already have this week's report (a weekly report: maintenance, or one added as weekly)."""
    done = {e.branch_id: e for e in Evaluation.objects.filter(branch__in=branches, kind=kind,
                                                               week_start=week)}
    return [{"branch": b, "count": 1 if b.pk in done else 0, "last": done[b.pk].date if b.pk in done else None}
            for b in branches]


def _existing(branch, date, report, user=None, night=None):
    """The live report a save on branch+date would update (same day, or same week for maintenance;
    a branch visit: this person's own visit that day; a quality visit: the day's visit or, with night=True,
    the night visit of that day)."""
    if not branch or not date:
        return None
    qs = Evaluation.objects.filter(branch=branch, kind=report)
    if report == "quality" and night is not None:
        qs = qs.filter(night=night)
    rt = rtype(report)
    if rt.per_person or rt.by_chain:   # a chain report is hidden from peers: never load or update someone else's
        qs = qs.filter(created_by=user)
    if rt.weekly:
        return qs.filter(week_start=week_start(date)).first()
    return qs.filter(date=date).first()


def _photos_by_item(evaluation):
    if not evaluation:
        return {}
    out = {}
    for p in LinePhoto.objects.filter(line__evaluation=evaluation).select_related("line"):
        out.setdefault(p.line.item_id, []).append(p)
    return out
