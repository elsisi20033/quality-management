"""What management needs to see without asking: targets per branch and per section, how far each one is from its
target, problems that show up across many branches (and whether that calls for training or a change of the
procedure), branches that get too few visits, and how well each person keeps to the visit plan."""
import datetime
import math
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse

from .general import current as general, grade
from .models import Branch, Item, PlannedVisit, Target, report_of, report_types, rtype, week_start
from .permissions import can

TARGET_STATES = {
    "hit": ("حقق الهدف", "good", "✓"),
    "near": ("قريب من الهدف", "mid", "≈"),
    "far": ("بعيد عن الهدف", "bad", "✗"),
}


# ── targets ──────────────────────────────────────────────────────────────────────────────────────────────────────

class Targets:
    """A report's targets. The one that counts, most specific first: this branch and section, every branch for this
    section, this branch overall, every branch overall. None = no target set."""

    def __init__(self, kind):
        self.kind = kind
        self.map = {(b, s): p for b, s, p in Target.objects.filter(kind=kind)
                    .values_list("branch_id", "section", "percent")}

    def __bool__(self):
        return bool(self.map)

    def get(self, branch_id=None, section=""):
        keys = [(branch_id, section), (None, section)] if section else []
        keys += [(branch_id, ""), (None, "")]
        for k in keys:
            if k in self.map:
                return self.map[k]
        return None


def target_status(pct, target):
    if pct is None or target is None:
        return None
    near = Decimal(general().target_near)   # this many points under the target or less: «قريب»
    return "hit" if pct >= target else "near" if pct >= target - near else "far"


def mark(pct, target):
    """Fields added to a row shown against its target."""
    st = target_status(pct, target)
    label, tone, sign = TARGET_STATES.get(st, ("", "", ""))
    return {"target": target, "t_status": st, "t_label": label, "t_tone": tone, "t_sign": sign,
            "t_gap": (pct - target) if st else None}


def goal_text(evaluation, before=None):
    """What to say when saving this report brought the branch to its target, or "". `before`: the report's percentage
    before an edit (None for a new report): one that was already on target isn't announced again."""
    target = Targets(evaluation.kind).get(evaluation.branch_id) if general().easy_goal else None
    percent = evaluation.totals()[2]
    if target_status(percent, target) != "hit" or target_status(before, target) == "hit":
        return ""
    return f"{evaluation.branch.name} حقق هدفه: \u2068{percent}%\u2069، والهدف \u2068{target.normalize():f}%\u2069."


def sections_of(kind):
    """The report's sections, in the order of its items."""
    out = []
    for s in Item.objects.filter(kind=kind, active=True).exclude(section="").order_by("order", "id") \
            .values_list("section", flat=True):
        if s not in out:
            out.append(s)
    return out


def _percent(value):
    value = (value or "").strip().replace("%", "").replace("٫", ".")
    value = value.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    if not value:
        return None
    try:
        p = Decimal(value).quantize(Decimal("0.1"))
    except InvalidOperation:
        raise ValueError(value)
    if not 0 < p <= 100:
        raise ValueError(value)
    return p


def targets_page(request):
    if not can(request.user, "targets.view"):
        raise PermissionDenied
    kinds = [t for t in report_types().values() if not t.by_chain]
    report = report_of(request.GET.get("report") or request.POST.get("report"))
    if report not in {t.key for t in kinds}:
        report = kinds[0].key if kinds else "quality"
    branches = list(Branch.objects.filter(active=True))
    sections = sections_of(report)
    url = reverse("targets") + (f"?report={report}" if report != "quality" else "")

    if request.method == "POST":
        if not can(request.user, "targets.edit"):
            raise PermissionDenied
        wanted, bad = {}, []
        for b in [None, *branches]:
            for i, s in enumerate(["", *sections]):
                field = f"t_{b.pk if b else 0}_{i}"
                try:
                    wanted[(b.pk if b else None, s)] = _percent(request.POST.get(field))
                except ValueError:
                    bad.append(f"{b.name if b else 'كل الفروع'} / {s or 'الإجمالي'}")
        if bad:
            messages.error(request, "الهدف لازم يكون رقم أكبر من صفر ولحد 100: " + "، ".join(bad))
            return redirect(url)
        have = {(t.branch_id, t.section): t for t in Target.objects.filter(kind=report)}
        n = 0
        with transaction.atomic():
            for key, pct in wanted.items():
                t = have.get(key)
                if pct is None:
                    if t:
                        t.delete()
                        n += 1
                elif t is None:
                    Target.objects.create(kind=report, branch_id=key[0], section=key[1], percent=pct)
                    n += 1
                elif t.percent != pct:
                    t.percent = pct
                    t.save(update_fields=["percent"])
                    n += 1
        messages.success(request, f"اتحفظت الأهداف ({n} تغيير)." if n else "مفيش تغيير.")
        return redirect(url)

    tg = Targets(report)
    rows = []
    for b in [None, *branches]:
        bid = b.pk if b else None
        cells = []
        for i, s in enumerate(["", *sections]):
            own = tg.map.get((bid, s))
            cells.append({"name": f"t_{bid or 0}_{i}", "value": own, "section": s,
                          # what counts when the box is empty
                          "inherit": None if own is not None else _inherit(tg, bid, s)})
        rows.append({"branch": b, "cells": cells})
    return render(request, "quality/targets.html", {
        "report": report, "report_label": rtype(report).name, "tab_types": kinds, "sections": sections,
        "rows": rows, "editable": can(request.user, "targets.edit"), "near": general().target_near,
    })


def _inherit(tg, branch_id, section):
    """The target a box gets from the boxes above it when it is left empty."""
    keys = []
    if branch_id and section:
        keys = [(None, section), (branch_id, ""), (None, "")]
    elif branch_id:
        keys = [(None, "")]
    elif section:
        keys = [(None, "")]
    for k in keys:
        if k in tg.map:
            return tg.map[k]
    return None


# ── problems across the company ──────────────────────────────────────────────────────────────────────────────────

ADVICE = {
    "procedure": ("🛠 مراجعة الإجراء", "بتحصل في أغلب الزيارات وفي فروع كتير: غالباً الطريقة نفسها أو الإمكانيات "
                                       "محتاجة تتغيّر، مش غلطة فرع لوحده."),
    "training": ("🎓 تدريب", "متفرقة على فروع كتير: تدريب قصير للفروع دي على البند ده غالباً يكفي."),
}


def company_problems(items, visited):
    """Items with a problem in many of the branches visited: at least «problem_branches» of «الإعدادات العامة» (3;
    or half of them when fewer were visited, never less than 2). Each item: label, full, section, seen, bad,
    fail_rate, branch_names (and key, optional). Problems in most visits («procedure_rate»: 50% or more) point to
    the procedure; scattered ones to training."""
    if visited < 2:
        return []
    s = general()
    need = max(2, min(s.problem_branches, math.ceil(visited / 2)))
    out = []
    for it in items:
        n = len(it["branch_names"])
        if n < need:
            continue
        advice = "procedure" if it["fail_rate"] >= s.procedure_rate else "training"
        out.append({**it, "branches_n": n, "share": round(n * 100 / visited), "advice": advice,
                    "advice_label": ADVICE[advice][0], "advice_why": ADVICE[advice][1]})
    out.sort(key=lambda it: (-it["branches_n"], -it["fail_rate"], it["label"]))
    return out


# ── visits ───────────────────────────────────────────────────────────────────────────────────────────────────────

def few_visits(rows, today):
    """([branches], average visits per branch): branches visited in the period, but less than half as often as the average branch (with 3 or more visited)."""
    if len(rows) < 3:
        return [], None
    avg = sum(r["visits"] for r in rows) / len(rows)
    out = [{"branch": r["branch"], "visits": r["visits"], "last": r["last_date"],
            "days": (today - r["last_date"]).days} for r in rows if r["visits"] * 2 < avg]
    out.sort(key=lambda r: (r["visits"], -r["days"]))
    return out, round(avg, 1)


def plan_compliance(start, end, today, people=None):
    """Per person, the visits planned from `start` to `end`: done (on the day or another day of that week), missed,
    and the share done of those already due. Worst first."""
    from .plans import week_status
    plans = []
    ws = week_start(start)
    while ws <= end:
        qs = PlannedVisit.objects.filter(date__range=(ws, ws + datetime.timedelta(days=6))) \
            .select_related("assignee", "branch")
        if people is not None:
            qs = qs.filter(assignee__in=people)
        plans += [p for p in week_status(list(qs), ws, today) if start <= p.date <= end]
        ws += datetime.timedelta(days=7)
    by_person = {}
    for p in plans:
        by_person.setdefault(p.assignee, []).append(p)

    def tally(ps):
        done = sum(1 for p in ps if p.state in ("done", "other_day"))
        on_day = sum(1 for p in ps if p.state == "done")
        missed = sum(1 for p in ps if p.state == "missed")
        due = done + missed
        pct = round(done * 100 / due) if due else None
        return {"planned": len(ps), "done": done, "on_day": on_day, "missed": missed, "left": len(ps) - due,
                "pct": pct, "grade": grade(pct),
                "on_day_pct": round(on_day * 100 / done) if done else None}

    rows = [{"u": u, **tally(ps), "missed_list": sorted((p for p in ps if p.state == "missed"), key=lambda p: p.date)}
            for u, ps in by_person.items()]
    rows.sort(key=lambda r: (r["pct"] if r["pct"] is not None else 999, -r["missed"],
                             r["u"].first_name or r["u"].username))
    return {"start": start, "end": end, "rows": rows, "total": tally(plans)}
