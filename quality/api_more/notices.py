"""What reached this person: their notifications (the bell), and the critical item an alert is about."""
from ..api import ApiError
from .common import _page


def data_notifications(bqs, unread_only=False, limit=50, offset=0, user=None):
    """This person's own notifications, the last first. Reading them here doesn't mark them as read."""
    from ..push_kinds import KINDS
    if user is None:
        raise ApiError(403, "not allowed: notifications belong to a person")
    labels = {code: label for code, label, _ in KINDS}
    mine = user.notifications.all()
    qs = mine.filter(read=False) if unread_only else mine
    limit, offset, rows = _page(qs, limit, offset, default=50)
    return {"count": qs.count(), "unread": mine.filter(read=False).count(), "limit": limit, "offset": offset,
            "results": [{"id": n.pk, "at": n.created_at, "text": n.text, "read": n.read, "kind": n.kind,
                         "kind_label": labels.get(n.kind, ""), "page": n.url} for n in rows]}


def _critical_line(pk, user):
    """The critical item, for whoever was told about it or may open its report."""
    from .. import workflow
    from ..models import EvaluationLine
    line = (EvaluationLine.objects.select_related("evaluation__branch", "evaluation__created_by")
            .filter(pk=pk, critical=True, evaluation__deleted_at__isnull=True).first())
    if line is None or (user is not None and not workflow.sees_critical(user, line)):
        raise ApiError(404, f"critical item {pk} not found")
    return line


def data_critical_item(bqs, pk, photo_ref, user=None):
    """«بند حرج اتقيّم 0»: the one item the alert is about, also before its report is approved."""
    from ..api import _branch, _user
    line = _critical_line(pk, user)
    e = line.evaluation
    return {"id": line.pk, "evaluation_id": e.pk, "date": e.date, "report": e.kind, "branch": _branch(e.branch),
            "created_by": _user(e.created_by), "item": line.item_name, "section": line.section, "rating": line.rating,
            "out_of": line.out_of, "rating_label": line.label, "note": line.note, "reading": line.value,
            "allowed": {"min": line.min_value, "max": line.max_value, "unit": line.unit} if line.value is not None else None,
            "photos": [photo_ref(p) for p in line.photos.all()]}


def critical_photo_for(bqs, pk, user=None):
    """A photo of a critical item, for whoever may see the item (they may not open the report yet)."""
    from ..models import LinePhoto
    p = LinePhoto.objects.filter(pk=pk).first()
    if p is None or not p.image:
        raise ApiError(404, f"photo {pk} not found")
    _critical_line(p.line_id, user)
    return p
