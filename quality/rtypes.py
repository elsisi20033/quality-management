"""Report types from «الفروع والبنود»: add a new kind of report next to quality, maintenance and branch visits,
change its settings, stop it or delete it. A report type is scored (its items rated with the rating scales) or a
checklist (each item done / not done); it is done once per branch per day, once per branch per week, or once per
person per branch per day; it is seen by whoever sees the branch, or only by its author and their managers. Who sees it, fills
it in, deletes it, approves it and writes its corrective action is its row in the jobs' permissions: a new type
starts with the same boxes as the report chosen in «صلاحياته زي». Each type may belong to a department (الجودة،
التشغيل، الدليفري...), whose dashboard counts it.
The three that come with the app keep their rules: only their name and icon change. Maintenance and branch visits
can be deleted like any other (while they have no reports); the quality evaluation can't."""
from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models import Max

from .models import (AUDIENCES, MODES, PERIODS, WEEK_ORDER, WEEKDAYS, ApprovalPolicy, Department, DigestSettings,
                     Evaluation, Item, PlannedVisit, ReportType)


def _choice(post, name, choices, default):
    value = post.get(name)
    return value if value in dict(choices) else default


def form_context():
    from .models import report_types
    return {"rt_weekdays": [(d, WEEKDAYS[d]) for d in WEEK_ORDER], "rt_modes": MODES, "rt_periods": PERIODS,
            "rt_audiences": AUDIENCES, "rt_like": [(k, t.name) for k, t in report_types().items()],
            "rt_departments": Department.in_order().filter(cost_only=False)}


def handle(request, kind):
    """POST actions; returns the report key to go back to (None = the page's default)."""
    post = request.POST
    if kind == "rtype_delete":
        return _delete(request)
    pk = post.get("id")
    t = ReportType.objects.filter(pk=pk).first() if pk and pk.isdigit() else None
    if pk and t is None:
        # a built-in type that isn't stored yet (only before its migration ran): store it first
        from .models import report_types
        t = report_types().get(post.get("key"))
    t = t or ReportType()
    name = " ".join(post.get("name", "").split())[:60]
    if not name:
        messages.error(request, "اكتب اسم التقرير.")
        return t.key or None
    t.name = name
    t.icon = "".join(post.get("icon", "").split())[:8] or "📋"
    if not t.builtin:
        t.mode = _choice(post, "mode", MODES, "scored")
        t.period = _choice(post, "period", PERIODS, "day")
        t.audience = _choice(post, "audience", AUDIENCES, "branch")
        t.active = bool(post.get("active")) if t.pk else True
    _due(post, t)
    if "follow_sent" in post:   # not sent (an older page) = kept
        t.follow = bool(post.get("follow"))
    # its department (the built-in ones too): any department, or none; not sent (an older page) = kept
    if "department" in post:
        dept = post.get("department", "")
        t.department = Department.objects.filter(pk=dept).first() if dept.isdigit() else None
    created = t.pk is None
    if created:
        top = ReportType.objects.aggregate(m=Max("id"), o=Max("order"))
        n = (top["m"] or 0) + 1
        while ReportType.objects.filter(key=f"r{n}").exists():
            n += 1
        t.key, t.order = f"r{n}", (top["o"] or 0) + 1
    try:
        with transaction.atomic():
            t.save()
    except IntegrityError:
        messages.error(request, f"فيه تقرير اسمه «{name}» قبل كده.")
        return t.key if not created else None
    if created:
        from .models import report_types
        from .permissions import copy_report_caps
        like = post.get("like") if post.get("like") in report_types() else "quality"
        copy_report_caps(like, t.key)
        messages.success(request, f"اتضاف «{name}» بنفس صلاحيات «{report_types()[like].name}» (تقدر تغيّرها من "
                                  "الوظائف). ضيف بنوده من «إضافة بند واحد» أو «إضافة بنود من الإكسيل».")
    else:
        messages.success(request, f"اتحفظت إعدادات «{name}».")
    return t.key


def _due(post, t):
    """The due time (any report seen by branch, the built-in ones too): empty time = no alert."""
    import datetime
    if t.per_person or t.by_chain:
        t.due_time, t.due_days = None, []
        return
    try:
        t.due_time = datetime.time.fromisoformat(post.get("due_time")) if post.get("due_time") else None
    except ValueError:
        t.due_time = None
    if t.weekly:
        day = post.get("due_day", "")
        t.due_days = [int(day)] if day.isdigit() and int(day) < 7 else [3]
    else:
        days = sorted({int(d) for d in post.getlist("due_days") if d.isdigit() and int(d) < 7})
        t.due_days = [] if len(days) == 7 else days


def _delete(request):
    t = ReportType.objects.filter(pk=request.POST.get("id")).first()
    if t is None or t.key == "quality":   # the quality evaluation is every page's default: it stays
        return None
    n = Evaluation.all_objects.filter(kind=t.key).count()
    if n:
        messages.error(request, f"«{t.name}» عليه {n} تقرير ومينفعش يتمسح. استخدم «إيقاف» بدل المسح: "
                                "التقارير القديمة بتفضل، ومحدش يقدر يعمل جديد.")
        return t.key
    with transaction.atomic():
        Item.objects.filter(kind=t.key).delete()
        ApprovalPolicy.objects.filter(kind=t.key).delete()
        PlannedVisit.objects.filter(kind=t.key).delete()
        for ds in DigestSettings.objects.all():
            if t.key in (ds.kinds or []):
                ds.kinds = [k for k in ds.kinds if k != t.key]
                ds.save(update_fields=["kinds"])
        t.delete()
        from .permissions import drop_report_caps
        drop_report_caps(t.key)
    messages.success(request, f"اتمسح «{t.name}» وبنوده.")
    return None


def reorder(request):
    """«ترتيب التقارير»: the types in the order they were dragged to. That order is the one every page lists them in
    (tabs, menus, filters, settings). Ids are the stored rows' pks (a built-in key for one not stored yet)."""
    from .models import forget_report_types, report_types
    types = report_types()
    by_pk = {str(t.pk): t for t in types.values() if t.pk}
    seen, ordered = set(), []
    for v in request.POST.getlist("ids"):
        t = by_pk.get(v) or types.get(v)
        if t is not None and t.key not in seen:
            seen.add(t.key)
            ordered.append(t)
    ordered += [t for k, t in types.items() if k not in seen]   # any left out keep their place at the end
    changed = 0
    with transaction.atomic():
        for pos, t in enumerate(ordered, 1):
            if t.pk is None:
                t.order = pos
                t.save()
                changed += 1
            elif t.order != pos:
                ReportType.objects.filter(pk=t.pk).update(order=pos)
                changed += 1
    forget_report_types()
    if changed:
        from .audit import note
        note("rtypes", "أنواع التقارير", "الترتيب", "اتغيّر ترتيب التقارير")
        messages.success(request, "اتحفظ ترتيب التقارير.")
    else:
        messages.info(request, "الترتيب زي ما هو.")
