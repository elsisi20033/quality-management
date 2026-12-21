"""«إعدادات الشكاوى»: problem types and causes, responsibles and departments, the simple lists and the alerts
(the alerts tab shows the complaints' part of quality/alerts/)."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from ..models import (
    COMPLAINT_BAND_CHOICES,
    COMPLAINT_OPTION_FLAGS,
    COMPLAINT_OPTION_KINDS,
    COMPLAINT_TIME_CHOICES,
    Complaint,
    ComplaintCause,
    ComplaintDepartment,
    ComplaintOption,
    ComplaintResponsible,
    ComplaintTimeSettings,
    ComplaintType,
    Item,
)
from ..permissions import can, department_choices, expand_jobs, require, roles
from . import time_setup
from .hours import DAY, hour_name
from .telling import BRANCH, OPS, _ops_people, branch_people, job_choices

# ── settings ───────────────────────────────────────────────────────────────────────────────────────────────────

TABS = [("types", "🧩", "المشاكل والأسباب"), ("resp", "🏢", "المسؤولين والإدارات"), ("channels", "📞", "طرق الطلب"),
        ("actions", "🤝", "الإجراءات وردود العميل"), ("comp", "🎁", "التعويض"), ("follow", "📋", "المتابعة"),
        ("time", "🕒", "تحليل الوقت"), ("alerts", "🔔", "التنبيهات")]


# simple lists shown on each tab: (kind, title, help)
SIMPLE = {
    "channels": [("channel", "طرق الطلب", "بتظهر كأزرار في شاشة الشكوى بنفس الترتيب. «الافتراضي»: الشكوى الجديدة "
                                          "بتبدأ عليه (أول واحد متعلم عليه).")],
    "actions": [("action", "الإجراء المتخذ", ""),
                ("reply", "رد العميل", "لو الرد متعلم عليه «يلزم تعويض»، الشاشة هتطلب «تم التعويض = نعم».")],
    "comp": [("comp", "أنواع التعويض", "لو النوع متعلم عليه «ليه تكلفة»، لازم تتكتب التكلفة بالجنيه.")],
    "follow": [("final", "الحالة النهائية وتقييم التشغيل", "اختيارات المراجعة (تحميل / إرضاء / تنبيه...)."),
               ("feedback", "نتيجة الفيد باك", "اللي بيختاره إرضاء العملاء بعد ما يكلم العميل."),
               ("safety", "إجراء مشرف الجودة (سلامة غذاء)",
                "اللي بيختاره مشرف الجودة لما ياخد شكوى سلامة غذاء، قبل ما يحدد المشكلة قائمة ولا لأ.")],
}


KIND_LABELS = dict(COMPLAINT_OPTION_KINDS)


def _next_order(qs):
    return (qs.order_by("-order").values_list("order", flat=True).first() or 0) + 1


def _used(field, name):
    return Complaint.objects.filter(**{field: name}).count()


def _uses(qs, field, extra_field):
    """{name: complaints that have it}, as the main cause / responsible or as one of the others."""
    used = dict(qs.values_list(field).annotate(n=Count("id")))
    for names in qs.exclude(**{extra_field: []}).values_list(extra_field, flat=True):
        for name in names or []:
            used[name] = used.get(name, 0) + 1
    return used


OPTION_FIELD = {"channel": "channel", "action": "action", "reply": "reply", "comp": "comp_type",
                "final": "final_status", "feedback": "feedback", "safety": "safety_action"}


@require("complaint_data.view")
def settings_page(request):
    tab = request.GET.get("tab") or request.POST.get("tab") or "types"
    if tab not in dict((k, t) for k, _, t in TABS):
        tab = "types"
    here = reverse("complaint_settings") + f"?tab={tab}"
    if request.method == "POST":
        what, action = request.POST.get("what", ""), request.POST.get("action", "")
        if not can(request.user, "complaint_data.delete" if action == "delete" else "complaint_data.edit"):
            raise PermissionDenied
        try:
            with transaction.atomic():
                anchor = _settings_post(request, what, action)
        except IntegrityError:
            messages.error(request, "الاسم ده موجود قبل كده.")
            return redirect(here)
        except ValueError as e:
            messages.error(request, str(e))
            return redirect(here)
        return redirect(here + (anchor or ""))
    ctx = {"tab": tab, "tabs": TABS}
    if tab == "types":
        sel = request.GET.get("t", "")
        types = list(ComplaintType.objects.prefetch_related("causes", "responsibles"))
        cur = next((t for t in types if str(t.pk) == sel), types[0] if types else None)
        used = dict(Complaint.objects.values_list("type").annotate(n=Count("id")))
        for t in types:
            t.used = used.get(t.name, 0)
        if cur:
            cause_used = _uses(Complaint.objects.filter(type=cur.name), "cause", "extra_causes")
            cur.cause_rows = [(x, cause_used.get(x.name, 0)) for x in cur.causes.all()]
            cur.resp_ids = {r.pk for r in cur.responsibles.all()}
            cur.item_ids = set(cur.items.values_list("pk", flat=True))
        ctx.update(types=types, cur=cur, responsibles=ComplaintResponsible.objects.all(),
                   quality_items=Item.objects.filter(kind="quality", active=True).order_by("section", "order", "pk"))
    elif tab == "resp":
        used = _uses(Complaint.objects, "responsible", "extra_responsibles")
        resps = list(ComplaintResponsible.objects.select_related("department"))
        for r in resps:
            r.used = used.get(r.name, 0)
        names = dict(job_choices())
        depts = list(ComplaintDepartment.objects.all())
        for dpt in depts:
            dpt.role_names = [names[code] for code in dpt.roles or [] if code in names]
            dpt.reaches = _reach_count(dpt.roles)
        ctx.update(resps=resps, depts=depts, jobs=job_choices())
    elif tab == "time":
        ctx.update(time=ComplaintTimeSettings.get(), bases=COMPLAINT_TIME_CHOICES, band_choices=COMPLAINT_BAND_CHOICES,
                   hours=[(h, hour_name(h)) for h in range(DAY)])
    elif tab == "alerts":
        pass   # the template shows {% part_alerts "complaints" %}
    else:
        lists = []
        for kind, title, help_ in SIMPLE[tab]:
            used = dict(Complaint.objects.values_list(OPTION_FIELD[kind]).annotate(n=Count("id")))
            rows = list(ComplaintOption.objects.filter(kind=kind))
            for r in rows:
                r.used = used.get(r.name, 0)
            lists.append({"kind": kind, "title": title, "help": help_, "rows": rows,
                          "flag": COMPLAINT_OPTION_FLAGS.get(kind, "")})
        ctx.update(lists=lists)
    return render(request, "quality/complaints/settings.html", ctx)


def _reach_count(codes):
    from django.contrib.auth import get_user_model

    from ..models import Branch
    if not codes:
        return 0
    jobs = [c for c in expand_jobs(codes) if c not in (OPS, BRANCH)]
    people = set(get_user_model().objects.filter(is_active=True, profile__role__in=jobs)
                 .values_list("pk", flat=True))
    for b in Branch.objects.filter(active=True) if OPS in codes or BRANCH in codes else []:
        if OPS in codes:
            people |= {u.pk for u in _ops_people(b)}
        if BRANCH in codes:
            people |= {u.pk for u in branch_people(b)}
    return len(people)


def _name(request, field="name"):
    name = " ".join(request.POST.get(field, "").split())[:100]
    if not name:
        raise ValueError("الاسم مطلوب.")
    return name


def _active(request):
    return bool(request.POST.get("active"))


def _count(request, field, current):
    """How many causes / responsibles a type allows: a whole number from 1 to 10 (1 = only the main one).
    Not sent (an older page): stays as it is."""
    value = request.POST.get(field)
    if value is None:
        return current
    if not value.isdigit() or not 1 <= int(value) <= 10:
        raise ValueError("أقصى عدد الأسباب والمتسببين لازم يكون رقم من 1 لـ 10.")
    return int(value)


def _order(request, obj):
    o = request.POST.get("order", "")
    if o.isdigit():
        obj.order = int(o)


def _settings_post(request, what, action):
    P = request.POST
    if what == "time":
        time_setup.save(request)
        return ""
    if what == "option":
        kind = P.get("kind", "")
        if kind not in KIND_LABELS:
            raise PermissionDenied
        if action == "add":
            o = ComplaintOption.objects.create(kind=kind, name=_name(request), flag=bool(P.get("flag")),
                                               order=_next_order(ComplaintOption.objects.filter(kind=kind)))
            messages.success(request, f"اتضاف «{o.name}».")
            return f"#o{o.pk}"
        o = get_object_or_404(ComplaintOption, pk=P.get("pk"), kind=kind)
        if action == "delete":
            _delete(request, o, _used(OPTION_FIELD[kind], o.name))
            return ""
        o.name, o.flag, o.active = _name(request), bool(P.get("flag")), _active(request)
        _order(request, o)
        o.save()
        messages.success(request, f"اتحفظ «{o.name}».")
        return f"#o{o.pk}"
    if what == "type":
        if action == "add":
            t = ComplaintType.objects.create(name=_name(request), order=_next_order(ComplaintType.objects))
            messages.success(request, f"اتضاف نوع «{t.name}»: ضيف أسبابه والمسؤولين عنه.")
            return _goto_type(request, t)
        t = get_object_or_404(ComplaintType, pk=P.get("pk"))
        if action == "delete":
            _delete(request, t, _used("type", t.name))
            return ""
        t.name, t.active, t.opens_capa = _name(request), _active(request), bool(P.get("opens_capa"))
        t.safety_pool = bool(P.get("safety_pool"))
        t.max_causes = _count(request, "max_causes", t.max_causes)
        t.max_responsibles = _count(request, "max_responsibles", t.max_responsibles)
        _order(request, t)
        t.save()
        t.responsibles.set(ComplaintResponsible.objects.filter(pk__in=[x for x in P.getlist("resp") if x.isdigit()]))
        if "items_set" in P:   # the quality items this type is about (complaints/visits.py)
            t.items.set(Item.objects.filter(kind="quality", pk__in=[x for x in P.getlist("item") if x.isdigit()]))
        messages.success(request, f"اتحفظ «{t.name}».")
        return _goto_type(request, t)
    if what == "cause":
        t = get_object_or_404(ComplaintType, pk=P.get("type"))
        if action == "add":
            x = ComplaintCause.objects.create(type=t, name=_name(request), order=_next_order(t.causes.all()))
            messages.success(request, f"اتضاف سبب «{x.name}» لـ«{t.name}».")
            return _goto_type(request, t)
        x = get_object_or_404(ComplaintCause, pk=P.get("pk"), type=t)
        if action == "delete":
            _delete(request, x, _uses(Complaint.objects.filter(type=t.name), "cause", "extra_causes").get(x.name, 0))
            return _goto_type(request, t)
        x.name, x.active = _name(request), _active(request)
        rid = P.get("responsible", "")
        x.responsible = t.responsibles.filter(pk=rid).first() if rid.isdigit() else None
        _order(request, x)
        x.save()
        messages.success(request, f"اتحفظ «{x.name}».")
        return _goto_type(request, t)
    if what == "resp":
        dept = ComplaintDepartment.objects.filter(pk=P.get("department")).first() if P.get("department", "").isdigit() else None
        if action == "add":
            r = ComplaintResponsible.objects.create(name=_name(request), department=dept,
                                                    asks_driver=bool(P.get("asks_driver")),
                                                    order=_next_order(ComplaintResponsible.objects))
            messages.success(request, f"اتضاف «{r.name}». اختاره في أنواع المشاكل اللي يظهر معاها.")
            return f"#r{r.pk}"
        r = get_object_or_404(ComplaintResponsible, pk=P.get("pk"))
        if action == "delete":
            _delete(request, r, _uses(Complaint.objects, "responsible", "extra_responsibles").get(r.name, 0))
            return ""
        r.name, r.department, r.asks_driver, r.active = (_name(request), dept, bool(P.get("asks_driver")),
                                                         _active(request))
        _order(request, r)
        r.save()
        messages.success(request, f"اتحفظ «{r.name}».")
        return f"#r{r.pk}"
    if what == "dept":
        valid = {*roles(), OPS, BRANCH, *(code for code, _ in department_choices())}
        codes = [c for c in P.getlist("roles") if c in valid]
        if action == "add":
            dpt = ComplaintDepartment.objects.create(name=_name(request), roles=codes,
                                                     order=_next_order(ComplaintDepartment.objects))
            messages.success(request, f"اتضافت «{dpt.name}».")
            return f"#d{dpt.pk}"
        dpt = get_object_or_404(ComplaintDepartment, pk=P.get("pk"))
        if action == "delete":
            _delete(request, dpt, Complaint.objects.filter(department_ref=dpt).count())
            return ""
        dpt.name, dpt.roles, dpt.active = _name(request), codes, _active(request)
        _order(request, dpt)
        dpt.save()
        messages.success(request, f"اتحفظت «{dpt.name}».")
        return f"#d{dpt.pk}"
    raise PermissionDenied


def _goto_type(request, t):
    return f"&t={t.pk}#type"


def _delete(request, obj, used):
    """A choice that complaints already use is stopped instead (old complaints and reports stay right)."""
    if used:
        obj.active = False
        obj.save()
        messages.warning(request, f"«{obj.name}» موجود في {used} شكوى، فاتوقف بدل ما يتمسح.")
    else:
        obj.delete()
        messages.success(request, f"اتمسح «{obj.name}».")
