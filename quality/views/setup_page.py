"""«الفروع والبنود»: adding / editing branches and the page with branches, items and report types."""
from decimal import Decimal

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Max
from django.db.models.deletion import ProtectedError
from django.shortcuts import redirect, render
from django.urls import reverse

from .. import undo
from ..models import (
    LOCATION_TYPES,
    REPORT_LABELS,
    Branch,
    Department,
    Evaluation,
    Item,
    Scales,
    any_report,
    report_types,
    rtype,
)
from ..permissions import can, require
from .setup_items import _parse_place, _save_matrix, import_items, parse_item_lines


def _branch_action(request, kind):
    name = " ".join(request.POST.get("name", "").split())
    branch = Branch.objects.filter(pk=request.POST.get("id")).first() if kind != "branch_add" else None
    if kind != "branch_add" and not branch:
        messages.error(request, "الفرع مش موجود.")
        return
    if kind in ("branch_add", "branch_edit"):
        if not name:
            messages.error(request, "اكتب اسم الفرع.")
            return
        if Branch.objects.filter(name=name).exclude(pk=branch.pk if branch else None).exists():
            messages.error(request, f"فيه فرع اسمه «{name}» بالفعل.")
            return
    location_type = request.POST.get("type")
    if location_type not in dict(LOCATION_TYPES):
        location_type = None
    place = None
    if kind in ("branch_add", "branch_edit") and "location" in request.POST:
        place = _parse_place(request.POST.get("location", ""), request.POST.get("radius", ""))
        if place == "bad":
            messages.error(request, "الموقع لازم يبقى «خط العرض, خط الطول» زي 30.044420, 31.235712 "
                                    "(انسخه من خرائط جوجل) أو سيبه فاضي.")
            return
    if kind == "branch_add":
        order = (Branch.objects.aggregate(m=Max("order"))["m"] or 0) + 1
        Branch.objects.create(name=name, order=order, type=location_type or "sales", **(place or {}))
        messages.success(request, f"تمت إضافة «{name}».")
    elif kind == "branch_edit":
        old = branch.name
        branch.name = name
        if request.POST.get("order", "").isdigit():
            branch.order = int(request.POST["order"])
        if location_type:
            branch.type = location_type
        for field, value in (place or {}).items():
            setattr(branch, field, value)
        branch.save()
        messages.success(request, f"تم حفظ «{name}»." if old == name else f"تم تغيير «{old}» إلى «{name}».")
    elif kind == "branch_toggle":
        branch.active = not branch.active
        branch.save(update_fields=["active"])
        messages.success(request, f"«{branch.name}» {'اتفعّل' if branch.active else 'اتوقف ومش هيظهر في التقييم الجديد'}.")
    elif kind == "branch_delete":
        count = branch.evaluation_set.count()
        if count:
            messages.error(request, f"مينفعش تمسح «{branch.name}» لأن عليه {count} تقييم. ممكن توقفه بدل المسح.")
            return
        try:
            branch.delete()
        except ProtectedError:   # it has complaints or legal records («محاضر»)
            messages.error(request, f"مينفعش تمسح «{branch.name}» لأن عليه شكاوى أو محاضر. ممكن توقفه بدل المسح.")
        else:
            undo.deleted(request, f"تم مسح «{branch.name}».")


def _setup_need(post):
    """The permission a «الفروع والبنود» action needs."""
    kind = post.get("kind") or ""
    if kind == "branch_delete":
        return "branches.delete"
    if kind.startswith("branch"):
        return "branches.edit"
    if kind == "rtype_delete":
        return "rtypes.delete"
    if kind in ("rtype_save", "rtype_order"):
        return "rtypes.edit"
    if kind == "scale_delete" or (kind == "items" and post.get("replace")) or (
            kind == "matrix" and any(k.startswith("del_") and v for k, v in post.items())):
        return "items.delete"
    return "items.edit"


@require("branches.view", "items.view", "rtypes.view")
def setup(request):
    """Manage branches (with type); paste items per location type; edit item/type scores in a matrix."""
    if request.method == "POST":
        if not can(request.user, _setup_need(request.POST)):
            raise PermissionDenied
        kind = request.POST.get("kind")
        report = any_report(request.POST.get("report"))
        here = reverse("setup") + ("" if report == "quality" else f"?report={report}")
        if kind and kind.startswith("branch"):
            _branch_action(request, kind)
            return redirect(here + "#branches")
        if kind == "matrix":
            _save_matrix(request)
            return redirect(here + "#matrix")
        if kind == "rtype_order":
            from ..rtypes import reorder
            reorder(request)
            return redirect(here + "#rtype-order")
        if kind in ("rtype_save", "rtype_delete"):
            from ..rtypes import handle as rtype_action
            back = rtype_action(request, kind)
            return redirect(reverse("setup") + (f"?report={back}" if back and back != "quality" else "")
                            + ("#rtype" if back else ""))
        if kind in ("scale_save", "scale_delete", "scale_default", "item_add"):
            from ..scales import handle
            return redirect(here + handle(request, kind, report))
        if kind == "items":
            location_type = request.POST.get("type")
            if location_type not in dict(LOCATION_TYPES):
                messages.error(request, "اختار النوع اللي البنود دي تخصه.")
                return redirect(here + "#paste")
            rows, bad = parse_item_lines(request.POST.get("text", ""), checklist=rtype(report).checklist)
            if bad:
                messages.error(request, f"سطور الدرجة فيها مش رقم: {', '.join(map(str, bad))}. ماتحفظش حاجة.")
            elif not rows:
                messages.error(request, "مفيش بنود في النص.")
            else:
                c = import_items(rows, location_type, replace=bool(request.POST.get("replace")), kind=report)
                label = dict(LOCATION_TYPES)[location_type]
                parts = [f"{c['new']} بند جديد", f"{c['linked']} بند موجود اتربط (مشترك)"]
                if c["updated"]:
                    parts.append(f"{c['updated']} درجة اتعدلت")
                if c["unlinked"]:
                    parts.append(f"{c['unlinked']} بند اتشال من «{label}»")
                messages.success(request, f"«{label}»: " + "، ".join(parts) + ".")
            return redirect(here + "#matrix")
        return redirect(here)

    types = LOCATION_TYPES
    report = any_report(request.GET.get("report"))
    rt = rtype(report)
    adding = request.GET.get("new") == "1"
    items = list(Item.objects.filter(active=True, kind=report).prefetch_related("scopes"))
    rows = []
    for item in items:
        by_type = {sc.location_type: sc.max_score for sc in item.scopes.all()}
        rows.append({"item": item, "cells": [(t, by_type.get(t)) for t, _ in types], "shared": len(by_type) > 1})
    totals = []
    for t, label in types:
        scores = [sc for r in rows for tt, sc in r["cells"] if tt == t and sc is not None]
        totals.append({"type": t, "label": label, "count": len(scores), "sum": sum(scores, Decimal("0"))})
    branches = Branch.objects.annotate(n_evals=Count("evaluation"))
    by_section = {}
    for r in rows:
        by_section.setdefault(r["item"].section or "", []).append(r)
    groups = [{"key": k, "list": v} for k, v in by_section.items()]
    scales = Scales()
    default = scales.default(report)
    scale_list = [sc for sc in scales.all.values() if sc.two_way or not rt.checklist]
    used = dict(Item.objects.filter(active=True, scale__isnull=False).values("scale").annotate(n=Count("id"))
                .values_list("scale", "n"))
    for sc in scale_list:
        sc.used = used.get(sc.pk, 0)
        sc.rows = sc.opts if rt.checklist else [*sc.opts, *([{}] * max(2, 5 - len(sc.options)))][:10]
        sc.defaults = [REPORT_LABELS.get(k, k) for k in sc.default_for or []]
    from ..rtypes import form_context
    return render(request, "quality/setup.html", {
        **form_context(), "rt": rt, "adding": adding, "tab_types": list(report_types().values()),
        "rt_reports": Evaluation.all_objects.filter(kind=report).count(),
        "scales": scale_list, "default_scale": default, "new_rows": range(2 if rt.checklist else 5),
        "branches": branches, "types": types, "rows": rows, "groups": groups, "totals": totals,
        "shared_count": sum(1 for r in rows if r["shared"]),
        "sections_list": sorted({i.section for i in items if i.section}),
        "report": report, "report_label": rt.name,
        # «الإدارة المسؤولة عن البند» (quality/owned/): empty = the branch
        "departments": list(Department.working()),
    })
