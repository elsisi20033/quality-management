"""«بلاغ جديد»: opening a claim for a branch, with a warning when one is already open about the same thing."""
from django.contrib import messages
from django.shortcuts import redirect, render

from ..images import InvalidImage, shrink
from ..models import Branch, Claim, ClaimSettings, ClaimUrgency, items_for_type, rtype
from ..permissions import allowed_branches, require
from .common import is_ready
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


def _same_open(branch, equipment, item):
    """The branch's claims that aren't closed about the same equipment or the same item."""
    name = " ".join(equipment.split()).casefold()
    still_open = Claim.objects.filter(branch=branch).exclude(state="closed").select_related("item")
    return [c for c in still_open
            if " ".join(c.equipment.split()).casefold() == name or (item and c.item_id == item.pk)]


@require("claim.edit")
def claim_new(request):
    s = ClaimSettings.get()
    if not is_ready(s):
        messages.error(request, "البلاغات لسه متظبطتش: لازم تتحدد إدارة الصيانة من الإعدادات الأول.")
        return redirect("claims")
    branches = list(allowed_branches(request.user, Branch.objects.filter(active=True)))
    picked = request.POST.get("branch") or request.GET.get("branch")
    branch = next((b for b in branches if str(b.pk) == picked), None)
    if not picked and len(branches) == 1:   # someone of one branch isn't asked for it
        branch = branches[0]
    urgencies = list(ClaimUrgency.objects.filter(active=True))
    groups = _item_groups(branch, s) if branch else []
    d, errors, same = {}, [], []
    if request.method == "POST" and branch:
        d = {name: request.POST.get(name, "").strip() for name in (*TEXTS, "item", "urgency")}
        item = next((i for _, items in groups for i in items if str(i.pk) == d["item"]), None)
        urgency = next((u for u in urgencies if str(u.pk) == d["urgency"]), None)
        if not d["equipment"]:
            errors.append("اكتب المعدة أو المكان اللي فيه العطل.")
        if not d["problem"]:
            errors.append("اكتب المشكلة.")
        if urgencies and urgency is None:
            errors.append("اختار درجة الاستعجال.")
        files = request.FILES.getlist("photos")
        if s.need_photo and not files:
            errors.append("صوّر العطل: الصورة مطلوبة.")
        same = _same_open(branch, d["equipment"], item) if not errors and not request.POST.get("same_ok") else []
        if not errors and not same:
            photos, errors = read_photos(files, s)
        if not errors and not same:
            claim = open_claim(request.user, branch, photos, equipment=d["equipment"][:120], problem=d["problem"],
                               interim=d["interim"], item=item, urgency=urgency)
            messages.success(request, "البلاغ اتبعت للصيانة.")
            return redirect("claim_detail", pk=claim.pk)
    known = sorted(set(Claim.objects.filter(branch=branch).values_list("equipment", flat=True))) if branch else []
    return render(request, "quality/claims/form.html", {
        "s": s, "branches": branches, "branch": branch, "urgencies": urgencies, "groups": groups, "known": known,
        "d": d, "errors": errors, "same": same, "lost_photos": bool(request.FILES)})
