"""Rating scales from «الفروع والبنود»: add / edit / delete a scale, pick each report's default, add one item.
A scale is a few options (a number 0–9 and a label, some marked «problem»); a rating is worth value / the top value.
A checklist's items may only use a scale of two options, 1 and 0 (RatingScale.two_way), as «متاح / غير متاح».
Lines keep a copy of the label and the problem flag, so changing a scale never changes old evaluations."""
from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models import Max

from . import undo
from .models import LOCATION_TYPES, REPORT_LABELS, Item, ItemScope, RatingScale, report_types, rtype

MAX_OPTIONS = 10


def parse_options(post, prefix):
    """Options typed in the scale form: rows `{prefix}value_N`, `{prefix}label_N`, `{prefix}problem_N`.
    Returns (options best first, errors)."""
    rows, errors = [], []
    for n in range(MAX_OPTIONS):
        label = " ".join(post.get(f"{prefix}label_{n}", "").split())[:60]
        raw = post.get(f"{prefix}value_{n}", "").strip()
        if not label and not raw:
            continue
        if not label:
            errors.append(f"الرقم {raw} من غير اسم.")
            continue
        try:
            value = int(raw)
        except ValueError:
            errors.append(f"«{label}»: الرقم لازم يكون من 0 لـ 9.")
            continue
        if not 0 <= value <= 9:
            errors.append(f"«{label}»: الرقم لازم يكون من 0 لـ 9.")
            continue
        rows.append({"value": value, "label": label, "problem": bool(post.get(f"{prefix}problem_{n}"))})
    values = [r["value"] for r in rows]
    if len(set(values)) != len(values):
        errors.append("كل اختيار لازم يكون له رقم مختلف.")
    if len(rows) < 2:
        errors.append("طريقة التقييم محتاجة اختيارين على الأقل.")
    elif max(values) == 0:
        errors.append("أعلى اختيار لازم رقمه أكبر من 0 (هو اللي بياخد الدرجة كاملة).")
    elif all(r["problem"] for r in rows):
        errors.append("لازم يكون فيه اختيار واحد على الأقل مش «خطأ».")
    return sorted(rows, key=lambda r: -r["value"]), errors


def _on_a_checklist(scale):
    """Whether a checklist's items use this scale: it then has to stay two options."""
    checklists = [key for key, t in report_types().items() if t.checklist]
    return bool(scale.pk) and scale.items.filter(active=True, kind__in=checklists).exists()


def _set_default(scale, report, on):
    """Make `scale` the default of `report` (only one scale is the default of a report)."""
    if on:
        for other in RatingScale.objects.exclude(pk=scale.pk):
            if report in (other.default_for or []):
                other.default_for = [k for k in other.default_for if k != report]
                other.save(update_fields=["default_for"])
        if report not in (scale.default_for or []):
            scale.default_for = [*(scale.default_for or []), report]
            scale.save(update_fields=["default_for"])
    elif report in (scale.default_for or []):
        scale.default_for = [k for k in scale.default_for if k != report]
        scale.save(update_fields=["default_for"])


def handle(request, kind, report):
    """POST actions of the scales card and the «add item» form. Returns the anchor to go back to."""
    post = request.POST
    if kind == "scale_save":
        pk = post.get("id")
        scale = RatingScale.objects.filter(pk=pk).first() if pk and pk.isdigit() else RatingScale()
        name = " ".join(post.get("name", "").split())[:80]
        options, errors = parse_options(post, "")
        if not name:
            errors.insert(0, "اكتب اسم لطريقة التقييم.")
        if not errors and not RatingScale(options=options).two_way and (
                rtype(report).checklist or _on_a_checklist(scale)):
            errors.append("بنود التشيك ليست محتاجة اختيارين بس: 1 (تمام) و0 (متعلّم عليه «خطأ»).")
        if errors:
            for e in errors:
                messages.error(request, e)
            return "#scales"
        scale.name, scale.options = name, options
        if not scale.pk:
            scale.order = (RatingScale.objects.aggregate(m=Max("order"))["m"] or 0) + 1
        try:
            with transaction.atomic():
                scale.save()
        except IntegrityError:
            messages.error(request, f"فيه طريقة تقييم اسمها «{name}» قبل كده.")
            return "#scales"
        if "default" in post:
            _set_default(scale, report, bool(post.get("default")))
        messages.success(request, f"اتحفظت طريقة التقييم «{name}». التقييمات القديمة زي ما هي، "
                                  "والجديد بيتطبق على التقييمات الجاية.")
        return "#scales"
    if kind == "scale_delete":
        scale = RatingScale.objects.filter(pk=post.get("id")).first()
        if scale:
            if scale.default_for:
                messages.error(request, f"«{scale.name}» افتراضية لـ "
                                        f"{'، '.join(REPORT_LABELS.get(k, k) for k in scale.default_for)}. "
                                        "اختار طريقة تانية افتراضية الأول.")
                return "#scales"
            n = scale.items.filter(active=True).count()
            scale.delete()
            undo.deleted(request, f"اتمسحت «{scale.name}»." + (f" الـ{n} بند اللي كانوا عليها رجعوا للطريقة "
                                                               "الافتراضية." if n else ""))
        return "#scales"
    if kind == "scale_default":
        scale = RatingScale.objects.filter(pk=post.get("scale")).first()
        if scale:
            _set_default(scale, report, True)
            messages.success(request, f"«{scale.name}» بقت طريقة التقييم الافتراضية لـ{REPORT_LABELS[report]}.")
        return "#scales"
    if kind == "item_add":
        return _add_item(request, report)
    return ""


def _add_item(request, report):
    from .views import _norm, _to_score
    post = request.POST
    name = _norm(post.get("name", ""))[:500]
    section = _norm(post.get("section", ""))[:150]
    if not name:
        messages.error(request, "اكتب نص البند.")
        return "#add-item"
    scores, bad = {}, []
    for t, label in LOCATION_TYPES:
        raw = post.get(f"score_{t}", "").strip()
        if raw:
            score = _to_score(raw)
            if score is None:
                bad.append(label)
            else:
                scores[t] = score
    if bad:
        messages.error(request, f"الدرجة مش رقم في: {'، '.join(bad)}.")
        return "#add-item"
    if not scores:
        messages.error(request, "اكتب درجة البند في نوع واحد على الأقل (فرع بيع / إنتاج / …).")
        return "#add-item"
    if Item.objects.filter(kind=report, active=True, name=name, section=section).exists():
        messages.error(request, "البند ده موجود بنفس الاسم والقسم. عدّله من الجدول.")
        return "#add-item"
    scale = RatingScale.objects.filter(pk=post.get("scale")).first() if post.get("scale", "").isdigit() else None
    with transaction.atomic():
        item = Item.objects.create(
            kind=report, name=name, section=section, short_name=_norm(post.get("short", ""))[:120], scale=scale,
            order=(Item.objects.aggregate(m=Max("order"))["m"] or 0) + 1)
        for t, score in scores.items():
            ItemScope.objects.create(item=item, location_type=t, max_score=score)
    messages.success(request, f"اتضاف البند «{name[:60]}».")
    return "#matrix"
