"""How a branch, a person, a report's place and a report summary look in the answers."""
from django.urls import reverse

from ..models import REPORT_LABELS, default_scale
from .core import TYPE_LABELS


def _grade(pct):
    from ..general import grade
    return grade(pct)


def _user(u):
    return (u.first_name or u.username) if u else None


def _branch(b):
    return {"id": b.pk, "name": b.name, "type": b.type, "type_label": TYPE_LABELS.get(b.type, b.type),
            "active": b.active}


def _place(e, user=None):
    """Where the phone was when the report was saved, compared with the branch's location. None for a signed-in
    user without the «geo» permission (user None: always)."""
    from ..permissions import can
    from ..tracking import evaluation_place
    if user is not None and not can(user, "geo.view"):
        return None
    place = evaluation_place(e)
    start = place.get("start")
    return {"status": place["status"], "text": place["text"], "distance_m": e.geo_distance_m,
            "accuracy_m": e.geo_accuracy, "no_location_reason": e.geo_error or None,
            "opened": start and {"status": start["status"], "text": start["text"], "distance_m": e.start_distance_m,
                                 "at": e.start_at},
            "minutes_open_to_save": place.get("minutes")}


def _counts(lines, kind):
    """How many items got each rating, best first: {"2": 5, "1": 1, "0": 0} (every value of the report's default
    scale, plus any other value an item's own scale gave)."""
    values = set(default_scale(kind).values) | {l.rating for l in lines}
    return {str(v): sum(1 for l in lines if l.rating == v) for v in sorted(values, reverse=True)}


def _eval_summary(e, user=None):
    lines = list(e.lines.all())
    score, max_total, pct = e.totals()
    return {
        "id": e.pk, "date": e.date, "report": e.kind, "report_label": REPORT_LABELS.get(e.kind, e.kind),
        "out_of": max((l.out_of for l in lines), default=default_scale(e.kind).top), "branch": _branch(e.branch),
        "score": score, "max_score": max_total, "percent": pct, "grade": _grade(pct),
        "counts": _counts(lines, e.kind),
        "problems": sum(1 for l in lines if l.problem),   # with the departments' items, as in the reports list
        "department_levels": _department_levels(lines),
        "place": _place(e, user),
        "night": e.night,   # a night visit (quality visits: 8 PM to 3 AM, or marked by hand)
        # approval of quality visits: "" for other reports and visits saved before the procedure started
        "approval": {"status": e.status, "label": e.status_label, "auto_approved": e.auto_approved,
                     "deadline": e.deadline} if e.status else None,
        "created_by": _user(e.created_by), "updated_by": _user(e.updated_by),
        "created_at": e.created_at, "updated_at": e.updated_at,
    }


def _department_levels(lines):
    """The percentage of each department that answers for items in the report (e.g. delivery): these items aren't
    in the branch's own score."""
    from ..owned import levels
    return [{"department": r["dept"].name, "score": r["score"], "max_score": r["max"], "percent": r["pct"],
             "problems": r["problems"]} for r in levels(lines)]


def _photo_url(request, photo):
    return request.build_absolute_uri(reverse("api_photo", args=[photo.pk]))
