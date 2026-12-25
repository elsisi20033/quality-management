"""«ملخص الشهر»: the paragraphs of a month; and for Claude, what to write for the monthly reports, and saving the paragraph it wrote for a branch
(the only tool that changes something: see monthly_summary.py). Needs the monthly report's settings permission."""
from ..api import ApiError, _as_date, _as_int, _branch, _user
from .common import _need


def data_summary_task(bqs, month=None, user=None):
    """The mode, what to write, the month (the one that ended, unless `month` is given) and its branches."""
    from .. import monthly_summary
    _need(user, "digest.edit")
    return monthly_summary.task(_as_date(month, "month") if month else None)


def data_summaries(bqs, month=None, user=None):
    """The paragraphs written for one month (the one that ended, unless `month` is given): their text and whether a
    manager approved them. Needs the monthly report's settings permission, as its page."""
    from ..models import MonthlySettings, MonthlySummary
    from ..monthly import first_of
    from ..monthly_summary import default_month
    _need(user, "digest.edit")
    month = first_of(_as_date(month, "month") or default_month())
    rows = MonthlySummary.objects.filter(month=month).select_related("branch", "written_by", "approved_by")
    return {"month": month, "mode": MonthlySettings.get().summary_mode, "results": [{
        "branch": _branch(s.branch), "text": s.text, "status": s.status, "status_label": s.get_status_display(),
        "written_by": _user(s.written_by), "written_at": s.written_at, "approved_by": _user(s.approved_by),
        "approved_at": s.approved_at} for s in rows]}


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
