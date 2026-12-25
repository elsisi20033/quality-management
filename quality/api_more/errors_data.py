"""«الأخطاء» for the API: the app's own faults."""
from .common import _need, _page

LONGEST_TRACE = 3000   # the end of the details says where it broke; the page has all of it


def data_errors(bqs, fixed=False, limit=30, offset=0, user=None):
    """What broke in the app, the last first: how many times, on which page, and the end of its details. `fixed`: the
    ones marked as fixed instead of the open ones. Needs «موارد الجهاز: يشوف»."""
    from ..general import current
    from ..models import AppError
    _need(user, "server.view")
    qs = AppError.objects.filter(fixed_at__isnull=not fixed)
    limit, offset, rows = _page(qs, limit, offset, default=30)
    return {"count": qs.count(), "limit": limit, "offset": offset, "kept_days": current().errors_keep_days,
            "results": [{"id": e.pk, "error": e.title, "place": e.place, "page": e.path, "method": e.method,
                         "last_user": e.user_label, "times": e.times, "first_at": e.first_at, "last_at": e.last_at,
                         "fixed_at": e.fixed_at, "details": e.trace[-LONGEST_TRACE:]} for e in rows]}
