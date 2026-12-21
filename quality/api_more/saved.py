"""«صانع التقارير» for the API: the saved reports this person may open, and running one of them."""
from django.http import QueryDict

from ..api import ApiError, _user
from .common import _need, _page, _range


def data_saved_reports(bqs, user=None):
    """The saved reports: this person's own and those shared with them. Needs «صانع التقارير: يشوف»."""
    from ..builder import saved
    from ..builder.sources import SOURCES
    _need(user, "builder.view")
    return {"results": [{"id": r.pk, "name": r.name, "data": r.source, "data_label": SOURCES[r.source].label,
                         "owner": _user(r.owner), "yours": r.owner_id == user.pk, "updated_at": r.updated_at}
                        for r in saved.visible(user)]}


def data_saved_report(bqs, pk, date_from=None, date_to=None, limit=100, offset=0, user=None):
    """One saved report worked out now, on the rows this person may see; its own period unless dates are given."""
    from ..builder import run, saved
    from ..builder.sources import available
    from ..builder.spec import Spec
    _need(user, "builder.view")
    report = saved.find(user, pk)
    if report is None:
        raise ApiError(404, f"saved report {pk} not found")
    source = next(s for s in available(user) if s.key == report.source)
    spec = Spec.read(source, source.fields(user), QueryDict(report.query))
    d_from, d_to = _range(date_from, date_to)
    spec.start, spec.end = _range(d_from or spec.start, d_to or spec.end)
    result = run(user, spec)
    texts = lambda row: [c.text for c in row]
    limit, offset, rows = _page(result.rows, limit, offset)
    return {"id": report.pk, "name": report.name, "from": spec.start, "to": spec.end, "rows_read": result.count,
            "cut": result.truncated, "count": len(result.rows), "limit": limit, "offset": offset,
            "columns": result.headers, "rows": [texts(r) for r in rows],
            "total": texts(result.total) if result.total else None,
            "summary": [{"name": n, "value": c.text} for n, c in result.summary]}
