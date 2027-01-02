"""The list of reports, one report's page, a critical item's page, and moving a report to another day or marking it a
night visit."""
from decimal import Decimal

from django.contrib import messages
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from .. import causes, hr, owned, previous, workflow
from ..approval import approval_context
from ..complaints.visits import visit_complaints
from ..models import (
    OPEN_STATUSES,
    VISIT_STATUSES,
    Branch,
    Evaluation,
    EvaluationChange,
    EvaluationLine,
    Scales,
    any_report,
    report_types,
    rtype,
)
from ..offline_visits import visit_info
from ..permissions import (
    allowed_branches,
    can,
    can_fill,
    may_delete,
    report_choices,
    require,
    scope_reports,
    sees_report,
    visit_authors,
)
from ..tracking import evaluation_place
from .entry_form import _grouped, _lock_state, _parse_date
from .entry_save import _night_clash_text

SORTS = {"new": "التاريخ: الأحدث أولاً", "old": "التاريخ: الأقدم أولاً"}


STATUS_FILTERS = {"open": "كل اللي لسه مفتوح", **dict(VISIT_STATUSES)}


def evaluation_list(request):
    from ..complaints import complaints_instead
    if go := complaints_instead(request, "list"):   # the «💬 الشكاوى» tab
        return go
    visible = allowed_branches(request.user)
    report = any_report(request.GET.get("report"))
    tabs = [t for t in report_types().values() if sees_report(request.user, t)]
    if report not in [t.key for t in tabs]:
        report = "quality"
    rt = rtype(report)
    if rt.by_chain:
        # seen by person (own + team, or everyone's), on any branch
        visible = Branch.objects.all() if visit_authors(request.user) is None else Branch.objects.filter(
            pk__in=scope_reports(request.user, Evaluation.objects.filter(kind=report)).values("branch_id"))
    qs = (scope_reports(request.user, Evaluation.objects.filter(kind=report))
          .select_related("branch", "created_by").prefetch_related("lines"))
    branch_id = request.GET.get("branch")
    date_from, date_to = _parse_date(request.GET.get("from")), _parse_date(request.GET.get("to"))
    if branch_id:
        qs = qs.filter(branch_id=branch_id)
    if date_from:
        qs = qs.filter(date__gte=date_from)
    if date_to:
        qs = qs.filter(date__lte=date_to)
    night = request.GET.get("night") if request.GET.get("night") in ("1", "0") and report == "quality" else ""
    if night:
        qs = qs.filter(night=night == "1")
    status = request.GET.get("status") if request.GET.get("status") in STATUS_FILTERS else ""
    if status == "open":
        qs = qs.filter(status__in=OPEN_STATUSES)
    elif status:
        qs = qs.filter(status=status)
    sort = request.GET.get("sort") if request.GET.get("sort") in SORTS else "new"
    qs = qs.order_by("date", "branch__name") if sort == "old" else qs.order_by("-date", "branch__name")
    rows = [(e, *e.totals()) for e in qs[:500]]
    avg = (sum(r[3] for r in rows) / len(rows)).quantize(Decimal("0.1")) if rows else None
    by_branch = {}
    for e, _, _, pct in rows:
        by_branch.setdefault((e.branch.name, e.branch_id), []).append(pct)
    branch_avgs = sorted(
        ({"name": name, "pk": pk, "pct": (sum(v) / len(v)).quantize(Decimal("0.1"))} for (name, pk), v in by_branch.items()),
        key=lambda b: b["pct"])
    # the choices without the branch: the best and the worst branch open their own reports with the rest kept
    same = request.GET.copy()
    same.pop("branch", None)
    return render(request, "quality/list.html", {
        "rows": rows, "avg": avg, "branches": visible,
        "best": branch_avgs[-1] if branch_avgs else None,
        "worst": branch_avgs[0] if len(branch_avgs) > 1 else None,
        "branch_count": len(branch_avgs), "same": same.urlencode(),
        "filtered": bool(branch_id or date_from or date_to or night or status),
        "f": {"branch": branch_id or "", "from": request.GET.get("from", ""), "to": request.GET.get("to", ""),
              "sort": sort, "report": report, "status": status, "night": night},
        "statuses": STATUS_FILTERS.items(),
        # the status filter: reports that go through approval (or still have some in it)
        "has_status": workflow.active(report) or Evaluation.objects.filter(kind=report).exclude(status="").exists(),
        "report": report, "rt": rt, "tab_types": tabs,
        "sorts": SORTS.items(),
        "can_add": report in report_choices(request.user),
    })


def critical_line(request, pk):
    """«بند حرج اتقيّم 0»: the one item the operations manager was told about, before the report is approved
    (they can't open the report itself until then). Whoever may open the report goes to it."""
    line = get_object_or_404(EvaluationLine.objects.select_related("evaluation__branch", "evaluation__created_by")
                             .prefetch_related("photos"), pk=pk, evaluation__deleted_at__isnull=True)
    e = line.evaluation
    if workflow.scope_for(request.user, Evaluation.objects.filter(pk=e.pk)).exists():
        return redirect(reverse("detail", args=[e.pk]) + f"#line-{line.pk}")
    if not workflow.sees_critical(request.user, line):
        raise Http404
    return render(request, "quality/critical.html", {"line": line, "e": e})


def evaluation_detail(request, pk):
    # people who look after the trash can still open a deleted evaluation (to check it before restoring)
    manager = Evaluation.all_objects if can(request.user, "trash.view") else Evaluation.objects
    evaluation = get_object_or_404(
        workflow.scope_for(request.user, manager.select_related("branch", "created_by", "updated_by")), pk=pk)
    lines = list(evaluation.lines.select_related("department", "item", "claim__dept").prefetch_related("photos"))
    score, max_total, percent = evaluation.totals()
    sections = []
    for name, group in _grouped(lines):
        # the branch's items of the section (all of them when the whole section is another department's)
        counted = owned.branch_lines(group) or group
        s = sum((l.score for l in counted), Decimal("0"))
        m = sum((l.max_score for l in counted), Decimal("0"))
        depts = {l.department for l in group}
        sections.append({
            "name": name, "lines": group, "score": s, "max": m,
            "pct": (s / m * 100).quantize(Decimal("0.1")) if m else Decimal("0"),
            # a section whose items are all another department's (quality/owned/) says so
            "all_moved": all(l.department_id and not owned.in_level(l) for l in group),   # nothing left to rate
            "dept": depts.pop() if len(depts) == 1 else None,
        })
    # how many items got each rating (by number and label: items may use different scales)
    # (every option of the report's default scale is listed, even at 0)
    default = Scales().default(evaluation.kind)
    counts = {(o["value"], o["label"]): {"r": o["value"], "n": 0, "tone": o["tone"], "label": o["label"]}
              for o in default.choices}
    for l in lines:
        c = counts.setdefault((l.rating, l.label), {"r": l.rating, "n": 0, "tone": l.tone, "label": l.label})
        c["n"] += 1
    counts = sorted(counts.values(), key=lambda c: (-c["tone"], -c["r"]))
    top = max((l.out_of for l in lines), default=default.top)
    can_edit = _can_edit(request.user, evaluation)
    return render(request, "quality/detail.html", {
        "e": evaluation, "sections": sections, "score": score, "max_total": max_total, "percent": percent,
        "counts": counts, "top": top,
        "certs": hr.board(evaluation),   # {line: the employees' health certificates}
        "changes": previous.changes(request.user, evaluation, lines),   # against the branch's report before it
        "visit_info": None if evaluation.deleted_at else visit_info(request.user, evaluation),
        # each department's own percentage, outside the branch's, and where its corrective actions are
        "owned": owned.report_levels(evaluation, lines),
        "moved": owned.moved_items(lines, request.user),   # the problems its claims moved to a department
        "can_edit": can_edit,
        "can_night": evaluation.kind == "quality" and not evaluation.deleted_at
                     and (can_edit or can(request.user, "visit_date.edit")),
        "can_delete": may_delete(request.user, evaluation) and _lock_state(request.user, evaluation) != "locked",
        **approval_context(request.user, evaluation),
        "history": list(evaluation.changes.all()) if can(request.user, "audit.view") else None,
        "place": evaluation_place(evaluation) if can(request.user, "geo.view") else None,
        # «اتنفذ فعلاً؟» for the branch's earlier actions, and the branch's recent complaints
        **causes.verify_context(request.user, evaluation),
        **(visit_complaints(request.user, evaluation.branch, evaluation.date) if evaluation.kind == "quality" else {}),
    })


def _can_edit(user, evaluation):
    return (evaluation.branch.active and not evaluation.deleted_at
            and can_fill(user, evaluation.rtype)
            and (evaluation.created_by_id == user.pk if evaluation.is_visit else True)
            and _lock_state(user, evaluation) != "locked")


def evaluation_night(request, pk):
    """Mark a quality visit as a night visit or not (whoever may edit it, and the quality manager / system admin)."""
    evaluation = get_object_or_404(scope_reports(request.user, Evaluation.objects.select_related("branch")),
                                   pk=pk, kind="quality")
    if request.method != "POST":
        return redirect("detail", pk=pk)
    if not (_can_edit(request.user, evaluation) or can(request.user, "visit_date.edit")):
        messages.error(request, "مش مسموحلك تعدّل الزيارة دي.")
        return redirect("detail", pk=pk)
    night = request.POST.get("night") == "1"
    if night != evaluation.night and evaluation.clashes(night=night):
        messages.error(request, _night_clash_text(night) + " امسحها أو غيّر تاريخها الأول.")
    elif night != evaluation.night:
        with transaction.atomic():
            evaluation.night = night
            evaluation.updated_by = request.user
            evaluation.save(update_fields=["night", "updated_by", "updated_at"])
            pct = evaluation.totals()[2]
            EvaluationChange.objects.create(
                evaluation=evaluation, user=request.user, created=False, old_percent=pct, new_percent=pct,
                user_label=request.user.get_full_name() or request.user.username,
                details=[{"kind": "night", "section": "", "item": "", "old": not night, "new": night}])
        messages.success(request, "اتعلّمت زيارة ليلية 🌙." if night else "اتشالت علامة الزيارة الليلية.")
    return redirect("detail", pk=pk)


@require("visit_date.edit")
def evaluation_change_date(request, pk):
    """Move an evaluation to another visit date (one quality visit by day and one at night per branch per day still
    applies)."""
    evaluation = get_object_or_404(scope_reports(request.user, Evaluation.objects.select_related("branch")), pk=pk)
    if request.method != "POST":
        return redirect("detail", pk=pk)
    new_date = _parse_date(request.POST.get("date"))
    old_date = evaluation.date
    if not new_date:
        messages.error(request, "اختار تاريخ صحيح.")
    elif new_date > timezone.localdate():
        messages.error(request, "مينفعش تاريخ الزيارة يكون في المستقبل.")
    elif new_date == old_date:
        messages.info(request, "ده نفس التاريخ، مفيش تغيير.")
    elif evaluation.clashes(new_date) and evaluation.is_visit:
        messages.error(request, f"فيه زيارة تانية لنفس الشخص لـ«{evaluation.branch.name}» بتاريخ {new_date:%Y-%m-%d} "
                                f"بالفعل. امسحها أو غيّر تاريخها الأول.")
    elif evaluation.clashes(new_date) and evaluation.is_maintenance:
        messages.error(request, f"فيه {evaluation.kind_label} تاني لـ«{evaluation.branch.name}» في نفس الأسبوع بالفعل "
                                f"(كل فرع له {evaluation.kind_label} واحد في الأسبوع). امسحه أو غيّر تاريخه الأول.")
    elif evaluation.clashes(new_date) and evaluation.kind == "quality":
        when = "ليلية" if evaluation.night else "نهارية"
        messages.error(request, f"فيه زيارة {when} تانية لـ«{evaluation.branch.name}» "
                                f"بتاريخ {new_date:%Y-%m-%d} بالفعل (كل فرع له زيارة نهارية وزيارة ليلية بس في اليوم). "
                                f"امسحها أو غيّر تاريخها الأول.")
    elif evaluation.clashes(new_date):
        messages.error(request, f"فيه {evaluation.kind_label} تاني لـ«{evaluation.branch.name}» بتاريخ {new_date:%Y-%m-%d} "
                                f"بالفعل (كل فرع له {evaluation.kind_label} واحد في اليوم). امسحه أو غيّر تاريخه الأول.")
    else:
        with transaction.atomic():
            evaluation.date = new_date
            evaluation.updated_by = request.user
            evaluation.save(update_fields=["date", "updated_by", "updated_at"])
            pct = evaluation.totals()[2]
            EvaluationChange.objects.create(
                evaluation=evaluation, user=request.user, created=False, old_percent=pct, new_percent=pct,
                user_label=request.user.get_full_name() or request.user.username,
                details=[{"kind": "date", "section": "", "item": "",
                          "old": old_date.isoformat(), "new": new_date.isoformat()}])
        messages.success(request, f"اتغيّر تاريخ الزيارة من {old_date:%Y-%m-%d} إلى {new_date:%Y-%m-%d}.")
    return redirect("detail", pk=pk)
