"""Items in «الفروع والبنود»: reading items pasted or imported from a file, and saving the items table (scores per
type of branch, critical items, readings)."""
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.db import transaction
from django.db.models import Max

from ..models import LOCATION_TYPES, Department, Item, ItemScope, RatingScale
from ..owned import set_item_department
from .entry_form import parse_reading


def _parse_place(text, radius):
    """{'latitude', 'longitude', 'radius_m'} from «30.0444, 31.2357» (or a Google Maps link with @lat,lng);
    empty text clears the location; 'bad' when it can't be read."""
    import re
    out = {}
    if str(radius).strip().isdigit():
        out["radius_m"] = max(30, min(int(radius), 5000))
    text = (text or "").strip()
    if not text:
        return {**out, "latitude": None, "longitude": None}
    m = re.search(r"(-?\d{1,2}(?:\.\d+)?)\s*[,،]\s*(-?\d{1,3}(?:\.\d+)?)", text.replace("%2C", ","))
    if not m:
        return "bad"
    lat, lng = Decimal(m.group(1)), Decimal(m.group(2))
    if not (-90 <= lat <= 90 and -180 <= lng <= 180) or (lat == 0 and lng == 0):
        return "bad"
    q = Decimal("0.000001")
    return {**out, "latitude": lat.quantize(q), "longitude": lng.quantize(q)}


def _norm(text):
    return " ".join(str(text or "").split())


def _to_score(value):
    try:
        d = Decimal(str(value).strip().replace(",", "."))
    except (InvalidOperation, ValueError):
        return None
    return d if d >= 0 else None


def parse_item_lines(text, checklist=False):
    """Rows pasted from Excel. Accepts «item, score, section» or «item, section, score» (a checklist: also «item,
    section», every item counting the same). Returns (rows, bad_lines)."""
    rows, bad = [], []
    for n, line in enumerate((l for l in text.splitlines() if l.strip()), 1):
        cols = [_norm(c) for c in (line.split("\t") if "\t" in line else line.split("|"))]
        cols += [""] * (3 - len(cols))
        name, b, c = cols[:3]
        if not name:
            continue
        if _to_score(b) is not None or (not b and _to_score(c) is None):
            score, section = (_to_score(b) if b else Decimal("1")), c
        elif _to_score(c) is not None:
            score, section = _to_score(c), b
        elif checklist:
            score, section = Decimal("1"), b
        else:
            bad.append(n)
            continue
        rows.append((name, section, score))
    return rows, bad


def import_items(rows, location_type, replace=False, kind="quality"):
    """Link rows (name, section, score) to a location type, in one report's items (quality or maintenance).
    Same name+section => same (shared) item. Returns counts dict."""
    counts = {"new": 0, "linked": 0, "updated": 0, "unlinked": 0}
    existing = {(_norm(i.name), _norm(i.section)): i for i in Item.objects.filter(kind=kind)}
    next_order = (Item.objects.aggregate(m=Max("order"))["m"] or 0) + 1
    seen, new_ids = set(), set()
    with transaction.atomic():
        for name, section, score in rows:
            item = existing.get((name, section))
            if item is None:
                item = Item.objects.create(name=name, section=section, order=next_order, kind=kind)
                existing[(name, section)] = item
                next_order += 1
                new_ids.add(item.pk)
                counts["new"] += 1
            elif not item.active:
                item.active = True
                item.save(update_fields=["active"])
            scope, created = ItemScope.objects.get_or_create(
                item=item, location_type=location_type, defaults={"max_score": score})
            if created and item.pk not in new_ids:
                counts["linked"] += 1
            elif scope.max_score != score:
                scope.max_score = score
                scope.save(update_fields=["max_score"])
                counts["updated"] += 1
            seen.add(item.pk)
        if replace:
            stale = (ItemScope.objects.filter(location_type=location_type, item__kind=kind)
                     .exclude(item_id__in=seen))
            counts["unlinked"] = stale.count()
            stale.delete()
    return counts


def _save_matrix(request):
    types = [t for t, _ in LOCATION_TYPES]
    ids = [int(x) for x in request.POST.getlist("ids") if x.isdigit()]
    scopes = {(sc.item_id, sc.location_type): sc for sc in ItemScope.objects.filter(item_id__in=ids)}
    bad, changed, deleted, reordered = [], 0, 0, False
    with transaction.atomic():
        for item_id in ids:
            if request.POST.get(f"del_{item_id}"):
                continue
            for t in types:
                raw = request.POST.get(f"s_{item_id}_{t}", "").strip()
                current = scopes.get((item_id, t))
                if raw == "":
                    if current:
                        current.delete()
                        changed += 1
                    continue
                score = _to_score(raw)
                if score is None:
                    bad.append(raw)
                    continue
                if current is None:
                    ItemScope.objects.create(item_id=item_id, location_type=t, max_score=score)
                    changed += 1
                elif current.max_score != score:
                    current.max_score = score
                    current.save(update_fields=["max_score"])
                    changed += 1
        for item in Item.objects.filter(pk__in=ids):
            if request.POST.get(f"del_{item.pk}"):
                # soft delete: hidden from new evaluations, history and reports keep working
                item.active = False
                item.save(update_fields=["active"])
                ItemScope.objects.filter(item=item).delete()
                deleted += 1
                continue
            fields = []
            short = _norm(request.POST.get(f"short_{item.pk}", ""))[:120]
            if f"short_{item.pk}" in request.POST and short != item.short_name:
                item.short_name, fields = short, fields + ["short_name"]
            name = _norm(request.POST.get(f"name_{item.pk}", ""))[:500]
            if f"name_{item.pk}" in request.POST:
                if not name:
                    bad.append(f"نص بند فاضي (#{item.pk})")
                elif name != item.name:
                    item.name, fields = name, fields + ["name"]
            section = _norm(request.POST.get(f"section_{item.pk}", ""))[:150]
            if f"section_{item.pk}" in request.POST and section != item.section:
                item.section, fields = section, fields + ["section"]
            if f"more_{item.pk}" in request.POST:   # «حرج» and the reading's range
                critical = request.POST.get(f"critical_{item.pk}") == "1"
                if critical != item.critical:
                    item.critical, fields = critical, fields + ["critical"]
                limits = []
                for key in ("min", "max"):
                    raw = request.POST.get(f"{key}_{item.pk}", "").strip()
                    value = parse_reading(raw) if raw else None
                    if raw and value is None:
                        bad.append(raw)
                        value = getattr(item, f"{key}_value")
                    limits.append(value)
                low, high = limits
                if low is not None and high is not None and low > high:
                    bad.append(f"«{item.label}»: أقل قيمة أكبر من أعلى قيمة")
                else:
                    unit = _norm(request.POST.get(f"unit_{item.pk}", ""))[:12]
                    for f, v in (("min_value", low), ("max_value", high), ("unit", unit)):
                        if getattr(item, f) != v:
                            setattr(item, f, v)
                            fields.append(f)
            dept_changed = False
            if f"dept_{item.pk}" in request.POST:   # «الإدارة المسؤولة عن البند» (quality/owned/)
                raw = request.POST.get(f"dept_{item.pk}", "")
                dept_id = int(raw) if raw.isdigit() and Department.objects.filter(pk=raw).exists() else None
                if dept_id != item.department_id:
                    set_item_department(item, dept_id)   # old reports follow too
                    dept_changed = True
            if f"scale_{item.pk}" in request.POST:
                raw = request.POST.get(f"scale_{item.pk}", "")
                scale_id = int(raw) if raw.isdigit() and RatingScale.objects.filter(pk=raw).exists() else None
                if scale_id != item.scale_id:
                    item.scale_id, fields = scale_id, fields + ["scale"]
            if fields:
                item.save(update_fields=fields)
            if fields or dept_changed:
                changed += 1
        if request.POST.get("reordered"):
            current = dict(Item.objects.filter(pk__in=ids).values_list("pk", "order"))
            for pos, item_id in enumerate(ids, 1):
                if item_id in current and current[item_id] != pos:
                    Item.objects.filter(pk=item_id).update(order=pos)
                    reordered = True
            if reordered:
                changed += 1
                from ..audit import note
                from ..models import report_label
                kinds = set(Item.objects.filter(pk__in=ids).values_list("kind", flat=True))
                note("items", "بنود", "، ".join(report_label(k) or k for k in kinds), "اتغيّر ترتيب البنود")
        if deleted:
            messages.success(request, f"اتحذف {deleted} بند.")
    if bad:
        messages.error(request, f"اتجاهلت قيم غلط: {', '.join(bad[:5])}")
    if changed:
        messages.success(request, f"تم حفظ {changed} تعديل.")
    elif not deleted and not bad:
        messages.info(request, "مفيش تغييرات.")
