"""«لوحة الإدارة»: one page per department (الجودة، التشغيل، الدليفري، الكول سنتر...) with what is its own:
its reports (the report types put in it, step 4) against their targets, the complaints that go to it, and its people.
The same summary goes into the weekly report for management («الإدارات»)."""
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db.models import Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .dashboard import PRESETS, _avg, grade, load_visits, period
from .insights import Targets, mark
from .models import Branch, Complaint, Department, report_types
from .owned import branch_levels
from .permissions import (DEPT_PREFIX, allowed_branches, can, department_jobs, roles, role_of, sees_report,
                          sees_unapproved)


def complaints_of(dept, complaints):
    """The complaints among `complaints` that go to `dept`: their complaint department names it («dept:<id>», step 2)
    or names one of its jobs."""
    codes = {f"{DEPT_PREFIX}{dept.pk}", *department_jobs(f"{DEPT_PREFIX}{dept.pk}")}
    from .models import ComplaintDepartment
    mine = [cd.pk for cd in ComplaintDepartment.objects.all() if codes & set(cd.roles or [])]
    return complaints.filter(department_ref_id__in=mine)


def summary(dept, start, end, branches, kinds=None, complaints=None, hide=True):
    """The department's numbers between `start` and `end` on `branches`: a row per report type of the department
    (only `kinds`, when given) with reports, average, grade and target; its complaints (when a queryset of the ones
    to count is given) and how many people its jobs have."""
    ids = list(branches.values_list("pk", flat=True))
    reports = []
    for key, t in report_types().items():
        if t.department_id != dept.pk or (kinds is not None and key not in kinds):
            continue
        visits = load_visits(ids, start, end, key, hide)
        avg = _avg([v["pct"] for v in visits])
        reports.append({"t": t, "count": len(visits), "avg": avg, "grade": grade(avg), **mark(avg, Targets(key).get())})
    # the items it answers for in the branches' reports (e.g. delivery in the quality report: quality/owned/):
    # a row of their own next to its reports, and each branch's level on the board
    owned = branch_levels(dept, branches, start, end, hide)
    if owned:
        reports.append({"t": SimpleNamespace(label="📥 بنود مسؤوليتها في تقارير الفروع",
                                             name="بنود مسؤوليتها في تقارير الفروع"),
                        "count": sum(r["count"] for r in owned["rows"]), "avg": owned["avg"],
                        "grade": owned["grade"]})
    out = {"dept": dept, "reports": reports, "owned": owned,
           "people": get_user_model().objects.filter(
               is_active=True, profile__role__in=department_jobs(f"{DEPT_PREFIX}{dept.pk}")).count()}
    if complaints is not None:
        mine = complaints_of(dept, complaints.filter(date__gte=start, date__lte=end))
        out["complaints"] = mine.count()
        out["compensation"] = mine.aggregate(total=Sum("comp_cost"))["total"] or 0
    return out


def board_page(request, pk):
    """One department's board, for the period chosen (this month by default), on the branches the person sees."""
    dept = get_object_or_404(Department, pk=pk)
    if not can(request.user, "departments.view"):
        raise PermissionDenied
    preset, start, end = period(request.GET, timezone.localdate())
    kinds = [k for k, t in report_types().items() if sees_report(request.user, t)]
    complaints = None
    if can(request.user, "complaint.view"):
        from .complaints import scoped
        complaints = scoped(request.user)
    data = summary(dept, start, end, allowed_branches(request.user).filter(active=True), kinds, complaints,
                   hide=not sees_unapproved(request.user))
    return render(request, "quality/department_board.html", {
        **data, "preset": preset, "presets": PRESETS.items(), "start": start, "end": end,
        "departments": Department.objects.filter(active=True)})


def my_board(request):
    """«لوحات الإدارات» from the menu: the board of the person's own department, else the first one."""
    if not can(request.user, "departments.view"):
        raise PermissionDenied
    job = roles().get(role_of(request.user))
    dept = (job.department if job and job.department and job.department.active else None) or \
        Department.objects.filter(active=True).first()
    if dept is None:
        raise PermissionDenied
    return redirect("department_board", pk=dept.pk)


def digest_rows(start, end):
    """The «الإدارات» part of the weekly report: every working department, on every branch, approved reports only."""
    branches = Branch.objects.filter(active=True)
    return [summary(d, start, end, branches, complaints=Complaint.objects.all())
            for d in Department.objects.filter(active=True)]
