"""«ملخص الشهر» for Claude: what to write for the monthly reports, and saving the paragraph it wrote for a branch
(the only tool that changes something: see monthly_summary.py). Needs the monthly report's settings permission."""
from ..api import ApiError, _as_date, _as_int
from .common import _need


def data_summary_task(bqs, month=None, user=None):
    """The mode, what to write, the month (the one that ended, unless `month` is given) and its branches."""
    from .. import monthly_summary
    _need(user, "digest.edit")
    return monthly_summary.task(_as_date(month, "month") if month else None)


def save_summary(bqs, branch_id, text, month=None, user=None):
    """Keeps the paragraph written for one branch; says whether it waits for approval or went in the report."""
    from .. import monthly_summary
    from ..models import Branch
    _need(user, "digest.edit")
    branch = Branch.objects.filter(pk=_as_int(branch_id, "branch_id"), active=True).first()
    if branch is None:
        raise ApiError(404, "no active branch with this id")
    if not (text or "").strip():
        raise ApiError(400, "'text' is empty")
    day = _as_date(month, "month") if month else monthly_summary.default_month()
    s = monthly_summary.save(branch, day, text, user)
    if s is None:
        raise ApiError(409, "the monthly summary is switched off in the monthly report's settings")
    return {"branch": branch.name, "month": s.month, "status": s.status,
            "status_label": s.get_status_display()}
