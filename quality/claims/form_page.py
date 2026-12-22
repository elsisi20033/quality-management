"""«بلاغ جديد»: opening a claim for a branch, with a warning when one is already open about the same thing."""
from django.contrib import messages
from django.shortcuts import redirect, render

from ..images import InvalidImage, shrink
from ..models import Branch, Claim, ClaimSettings, ClaimUrgency, items_for_type, rtype
from ..permissions import allowed_branches, require
from .common import ready_kinds, route_departments
from .flow import open_claim

TEXTS = ("equipment", "problem", "interim")


def read_photos(files, s):
    """The uploaded photos, shrunk: ([(image, its size before)], [errors])."""
    if len(files) > s.max_photos:
        return [], [f"أقصى عدد صور {s.max_photos}."]
    photos, errors = [], []
    for f in files:
        try:
            photos.append(shrink(f))
        except InvalidImage as e:
            errors.append(f"«{f.name}»: {e}")
    return photos, errors


def _item_groups(branch, s):
    """The branch's items to choose from, by report and section: [(title, [items])]. Another department's are left
    out: their score isn't the branch's."""
    groups = {}
    for kind in s.kinds or []:
        for item in items_for_type(branch.type, kind):
            if not item.department_id:
                groups.setdefault(f"{rtype(kind).name} — {item.section or 'بدون قسم'}", []).append(item)
    return list(groups.items())


def _same_open(branch, kind, equipment, item):
    """The branch's claims of this kind that aren't over yet about the same equipment or the same item."""
    name = " ".join(equipment.split()).casefold()
    still_open = Claim.objects.filter(branch=branch, kind=kind).exclude(state__in=("closed", "rejected")).select_related("item")
    return [c for c in still_open
            if " ".join(c.equipment.split()).casefold() == name or (item and c.item_id == item.pk)]


@require("claim.edit")
def claim_new(request):
    s = ClaimSettings.get()
    ready = ready_kinds(s)
    kind = (request.POST.get("kind", "maintenance") if request.method == "POST"
            else request.GET.get("kind") or next(iter(ready), ""))
    if kind not in ready:
        messages.error(request, "النوع ده من البلاغات مقفول، أو لسه إدارة الصيانة متحددتش في الإعدادات.")
        return redirect("claims")
    departments = route_departments(s) if kind == "operations" else []
    branches = list(allowed_branches(request.user, Branch.objects.filter(active=True)))
    picked = request.POST.get("branch") or request.GET.get("branch")
    branch = next((b for b in branches if str(b.pk) == picked), None)
    if not picked and len(branches) == 1:   # someone of one branch isn't asked for it
        branch = branches[0]
    urgencies = list(ClaimUrgency.objects.filter(active=True))
    groups = _item_groups(branch, s) if branch else []
    d, errors, same = {}, [], []
    if request.method == "POST" and branch:
        d = {name: request.POST.get(name, "").strip() for name in (*TEXTS, "item", "urgency", "suggested")}
        item = next((i for _, items in groups for i in items if str(i.pk) == d["item"]), None)
        urgency = next((u for u in urgencies if str(u.pk) == d["urgency"]), None)
        suggested = next((x for x in departments if str(x.pk) == d["suggested"]), None)
        if not d["equipment"]:
            errors.append("اكتب المعدة أو المكان اللي فيه العطل." if kind == "maintenance" else "اكتب الموضوع أو الصنف.")
        if not d["problem"]:
            errors.append("اكتب المشكلة.")
        if urgencies and urgency is None:
            errors.append("اختار درجة الاستعجال.")
        files = request.FILES.getlist("photos")
        if s.need_photo and not files:
            errors.append("صوّر المشكلة: الصورة مطلوبة.")
        same = _same_open(branch, kind, d["equipment"], item) if not errors and not request.POST.get("same_ok") else []
        if not errors and not same:
            photos, errors = read_photos(files, s)
        if not errors and not same:
            claim = open_claim(request.user, branch, photos, kind=kind, suggested=suggested, equipment=d["equipment"][:120], problem=d["problem"],
                               interim=d["interim"], item=item, urgency=urgency)
            messages.success(request, "البلاغ اتبعت لمديرك يوافق عليه." if claim.is_ops else "البلاغ اتبعت للصيانة.")
            return redirect("claim_detail", pk=claim.pk)
    known = sorted(set(Claim.objects.filter(branch=branch, kind=kind).values_list("equipment", flat=True))) if branch else []
    return render(request, "quality/claims/form.html", {
        "kind": kind, "kinds": [k for k in Claim.KINDS if k[0] in ready], "departments": departments,
        "s": s, "branches": branches, "branch": branch, "urgencies": urgencies, "groups": groups, "known": known,
        "d": d, "errors": errors, "same": same, "lost_photos": bool(request.FILES)})
