"""Supplier / receiving evaluation (تقييم الموردين): a report per delivery, its list with a summary per supplier, and
the settings it uses (products, suppliers, rejection reasons). Also the «الإعدادات» page that gathers every settings
page of the system.

Each report: product, supplier, total quantity, the quantity rejected for food safety and for quality with the reasons
of each group ticked (plus other reasons written by hand), acceptance notes ticked (plus free text) and photos.

Permissions: «supplier.view / edit / delete» for the reports, «supplier_data.view / edit / delete» for the products,
suppliers, reasons and acceptance notes.
"""
import datetime
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from .general import current as general
from .images import InvalidImage, shrink
from .models import REASON_GROUPS, Product, RejectReason, Supplier, SupplierPhoto, SupplierReport
from .permissions import can, require

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫,", "01234567890123456789..")


def _qty(value):
    """A quantity from the form (Arabic digits and comma allowed), or None."""
    try:
        q = Decimal((value or "").strip().translate(_DIGITS))
    except InvalidOperation:
        return None
    return q if q.is_finite() and q >= 0 else None


def _date(value):
    try:
        return datetime.date.fromisoformat(value or "")
    except ValueError:
        return None


def scoped(user):
    """Reports this user may open."""
    if not can(user, "supplier.view"):
        return SupplierReport.objects.none()
    return SupplierReport.objects.select_related("created_by", "updated_by").prefetch_related("photos")


def _summary(reports):
    """Per supplier: deliveries, quantities, rejection %, and the reasons most given; plus the reasons overall."""
    by_supplier, reasons = {}, {}
    for r in reports:
        s = by_supplier.setdefault(r.supplier_name, {"name": r.supplier_name, "supplier_id": r.supplier_id, "count": 0,
                                                     "rejected_count": 0, "total": Decimal("0"),
                                                     "rejected": Decimal("0"), "safety": Decimal("0"),
                                                     "quality": Decimal("0"), "reasons": {}})
        s["count"] += 1
        s["total"] += r.total_qty
        s["rejected"] += r.rejected_qty
        s["safety"] += r.rejected_safety
        s["quality"] += r.rejected_quality
        if r.rejected_qty:
            s["rejected_count"] += 1
        names = [("safety", n) for n in r.safety_reasons or []] + [("quality", n) for n in r.quality_reasons or []]
        if r.other_reason.strip():
            names.append(("other", "أسباب أخرى"))
        for key in names:
            s["reasons"][key[1]] = s["reasons"].get(key[1], 0) + 1
            reasons[key] = reasons.get(key, 0) + 1
    rows = []
    for s in by_supplier.values():
        s["percent"], s["safety_pct"], s["quality_pct"] = (_pct(s["rejected"], s["total"]),
                                                           _pct(s["safety"], s["total"]), _pct(s["quality"], s["total"]))
        s["top"] = sorted(s["reasons"].items(), key=lambda kv: -kv[1])[:3]
        s["safety_grade"], s["quality_grade"] = _grade(s["safety_pct"]), _grade(s["quality_pct"])
        rows.append(s)
    rows.sort(key=lambda s: (-s["safety_pct"], -s["quality_pct"], s["name"]))
    top = max(reasons.values()) if reasons else 0
    groups = []
    for g, title in (("safety", "سلامة الغذاء"), ("quality", "الجودة"), ("other", "")):
        items = [{"name": n, "count": c, "width": round(c * 100 / top) if top else 0}
                 for (gg, n), c in sorted(reasons.items(), key=lambda kv: -kv[1]) if gg == g]
        if items:
            groups.append({"key": g, "title": title, "items": items})
    return rows, groups


def _pct(q, total):
    return (q / total * 100).quantize(Decimal("0.1")) if total else Decimal("0")


def _grade(percent):
    """Colour of a rejection rate: up to 10% good, up to 25% middling, more is bad."""
    return "good" if percent <= 10 else "mid" if percent <= 25 else "bad"


@require("supplier.view")
def report_list(request):
    today = timezone.localdate()
    start = _date(request.GET.get("from")) or today.replace(day=1)
    end = _date(request.GET.get("to")) or today
    qs = scoped(request.user).filter(date__gte=start, date__lte=end)
    f = {k: request.GET.get(k, "") for k in ("supplier", "product")}
    if f["supplier"].isdigit():
        qs = qs.filter(supplier_id=f["supplier"])
    if f["product"].isdigit():
        qs = qs.filter(product_id=f["product"])
    reports = list(qs)
    summary, reasons = _summary(reports)
    total = sum((r.total_qty for r in reports), Decimal("0"))
    rejected = sum((r.rejected_qty for r in reports), Decimal("0"))
    safety = sum((r.rejected_safety for r in reports), Decimal("0"))
    return render(request, "quality/suppliers/list.html", {
        "reports": reports[:300], "more": max(len(reports) - 300, 0), "summary": summary, "reasons": reasons,
        "count": len(reports), "total": total, "rejected": rejected, "safety": safety, "quality": rejected - safety,
        "percent": _pct(rejected, total), "safety_pct": _pct(safety, total), "quality_pct": _pct(rejected - safety, total),
        "start": start, "end": end, "f": f,
        "suppliers": Supplier.objects.all(), "products": Product.objects.all(),
    })


@require("supplier.view")
def report_detail(request, pk):
    report = get_object_or_404(scoped(request.user), pk=pk)
    return render(request, "quality/suppliers/detail.html", {"r": report})


# the ticked lists of a report, by group: (form field, report field)
TICKS = {"safety": ("safety_reasons", "safety_reasons"), "quality": ("quality_reasons", "quality_reasons"),
         "accept": ("accept_checks", "accept_checks")}


def _choices(report):
    """{group: [names]}: the active items of each group, plus any ticked on this report that were stopped since."""
    out = {g: [] for g, _ in REASON_GROUPS}
    for r in RejectReason.objects.filter(active=True):
        out[r.group].append(r.name)
    for g, (_, field) in TICKS.items():
        out[g] += [n for n in (getattr(report, field) if report else []) if n not in out[g]]
    return out


@require("supplier.edit")
def report_form(request, pk=None):
    report = get_object_or_404(scoped(request.user), pk=pk) if pk else None
    products = Product.objects.filter(Q(active=True) | Q(pk=getattr(report, "product_id", None)))
    suppliers = Supplier.objects.filter(Q(active=True) | Q(pk=getattr(report, "supplier_id", None)))
    choices = _choices(report)
    errors, data = [], {}
    if request.method == "POST":
        P = request.POST
        data = {"date": P.get("date", ""), "product": P.get("product", ""), "supplier": P.get("supplier", ""),
                "total_qty": P.get("total_qty", ""), "rejected_safety": P.get("rejected_safety", ""),
                "rejected_quality": P.get("rejected_quality", ""),
                "other_reason": P.get("other_reason", "").strip(), "acceptance_notes": P.get("acceptance_notes", "").strip()}
        for g, (name, _) in TICKS.items():
            data[name] = [n for n in P.getlist(name) if n in choices[g]]
        date = _date(data["date"])
        product = products.filter(pk=data["product"]).first() if data["product"].isdigit() else None
        supplier = suppliers.filter(pk=data["supplier"]).first() if data["supplier"].isdigit() else None
        total = _qty(data["total_qty"])
        safety, quality = _qty(data["rejected_safety"] or "0"), _qty(data["rejected_quality"] or "0")
        uploads = request.FILES.getlist("photos")
        remove = {int(x) for x in P.getlist("remove_photo") if x.isdigit()}
        kept = report.photos.exclude(pk__in=remove).count() if report else 0
        if not date:
            errors.append("اختار التاريخ.")
        elif date > timezone.localdate():
            errors.append("التاريخ لسه مجاش.")
        if not product:
            errors.append("اختار المنتج.")
        if not supplier:
            errors.append("اختار المورد.")
        if total is None or total <= 0:
            errors.append("اكتب الكمية الإجمالية (رقم أكبر من صفر).")
        if safety is None or quality is None:
            errors.append("الكمية المرفوضة لازم تكون رقم.")
        else:
            if total is not None and safety + quality > total:
                errors.append("الكمية المرفوضة (سلامة الغذاء + الجودة) أكبر من الكمية الإجمالية.")
            if safety and not data["safety_reasons"] and not data["other_reason"]:
                errors.append("فيه كمية مرفوضة لسلامة الغذاء: علّم السبب أو اكتبه في «أسباب أخرى».")
            if quality and not data["quality_reasons"] and not data["other_reason"]:
                errors.append("فيه كمية مرفوضة للجودة: علّم السبب أو اكتبه في «أسباب أخرى».")
        most = general().photos_supplier
        if kept + len(uploads) > most:
            errors.append(f"أقصى عدد صور {most}.")
        shrunk = []
        if not errors:
            for f in uploads:
                try:
                    shrunk.append(shrink(f))
                except InvalidImage as e:
                    errors.append(f"«{f.name}»: {e}")
        if not errors:
            with transaction.atomic():
                r = report or SupplierReport(created_by=request.user)
                r.date, r.product, r.supplier = date, product, supplier
                if not report or report.product_id != product.pk:
                    r.product_name, r.unit = product.name, product.unit
                if not report or report.supplier_id != supplier.pk:
                    r.supplier_name = supplier.name
                r.total_qty, r.rejected_safety, r.rejected_quality = total, safety, quality
                r.safety_reasons = data["safety_reasons"] if safety else []
                r.quality_reasons = data["quality_reasons"] if quality else []
                r.other_reason = data["other_reason"] if safety or quality else ""
                r.accept_checks, r.acceptance_notes = data["accept_checks"], data["acceptance_notes"]
                r.updated_by = request.user
                r.save()
                if remove:
                    for photo in r.photos.filter(pk__in=remove):
                        photo.delete()
                for content, original in shrunk:
                    SupplierPhoto.objects.create(report=r, image=content, size_bytes=content.size,
                                                 original_bytes=original)
            messages.success(request, "اتحفظ تقييم المورد." if not report else "اتعدّل تقييم المورد.")
            return redirect("supplier_detail", pk=r.pk)
    elif report:
        data = {"date": report.date.isoformat(), "product": str(report.product_id or ""),
                "supplier": str(report.supplier_id or ""), "total_qty": _plain(report.total_qty),
                "rejected_safety": _plain(report.rejected_safety), "rejected_quality": _plain(report.rejected_quality),
                "other_reason": report.other_reason, "acceptance_notes": report.acceptance_notes,
                **{name: list(getattr(report, field) or []) for name, field in TICKS.values()}}
    else:
        data = {"date": timezone.localdate().isoformat(), **{name: [] for name, _ in TICKS.values()}}
    return render(request, "quality/suppliers/form.html", {
        "r": report, "d": data, "errors": errors, "products": products, "suppliers": suppliers,
        "choices": choices, "max_photos": general().photos_supplier, "today": timezone.localdate(),
    })


def _plain(q):
    """12.50 -> "12.5", 3.00 -> "3"."""
    return format(q.normalize(), "f")


@require("supplier.delete")
def report_delete(request, pk):
    report = get_object_or_404(scoped(request.user), pk=pk)
    if request.method != "POST":
        return redirect("supplier_detail", pk=pk)
    label = f"{report.supplier_name} — {report.product_name} ({report.date:%Y-%m-%d})"
    with transaction.atomic():
        for photo in report.photos.all():
            photo.delete()
        report.delete()
    messages.success(request, f"اتمسح تقييم «{label}».")
    return redirect("suppliers")


# ── settings: products, suppliers, rejection reasons ───────────────────────────────────────────────────────────

LISTS = {
    "products": {"model": Product, "title": "المنتجات", "one": "منتج", "icon": "📦",
                 "fields": [("name", "المنتج"), ("unit", "الوحدة")]},
    "suppliers": {"model": Supplier, "title": "الموردين", "one": "مورد", "icon": "🚚",
                  "fields": [("name", "المورد"), ("contact", "المسؤول"), ("phone", "التليفون"), ("notes", "ملاحظات")]},
    "reasons": {"model": RejectReason, "title": "أسباب الرفض", "one": "سبب", "icon": "⛔",
                "fields": [("name", "السبب")], "groups": ("safety", "quality")},
    "accept": {"model": RejectReason, "title": "ملاحظات القبول", "one": "ملاحظة", "icon": "📝",
               "fields": [("name", "الملاحظة")], "groups": ("accept",)},
}


@require("supplier_data.view")
def data_settings(request):
    tab = request.GET.get("tab") or request.POST.get("tab") or "products"
    if tab not in LISTS:
        tab = "products"
    spec = LISTS[tab]
    Model = spec["model"]
    here = reverse("supplier_data") + f"?tab={tab}"
    if request.method == "POST":
        action = request.POST.get("action")
        if not can(request.user, "supplier_data.delete" if action == "delete" else "supplier_data.edit"):
            raise PermissionDenied
        obj = None
        groups = spec.get("groups")
        if action in ("save", "delete"):
            obj = get_object_or_404(Model.objects.filter(group__in=groups) if groups else Model,
                                    pk=request.POST.get("pk"))
        if action == "delete":
            obj.delete()   # reports keep the name they were saved with
            messages.success(request, f"اتمسح «{obj.name}».")
            return redirect(here)
        values = {k: request.POST.get(k, "").strip()[:Model._meta.get_field(k).max_length] for k, _ in spec["fields"]}
        if not values["name"]:
            messages.error(request, "الاسم مطلوب.")
            return redirect(here)
        obj = obj or Model(order=(Model.objects.order_by("-order").values_list("order", flat=True).first() or 0) + 1)
        for k, v in values.items():
            setattr(obj, k, v)
        if groups:
            group = request.POST.get("group")
            obj.group = group if group in groups else (obj.group if obj.pk else groups[0])
        if action == "save":
            obj.active = bool(request.POST.get("active"))
            order = request.POST.get("order", "")
            if order.isdigit():
                obj.order = int(order)
        try:
            with transaction.atomic():
                obj.save()
        except IntegrityError:
            messages.error(request, f"«{values['name']}» موجود قبل كده.")
            return redirect(here)
        messages.success(request, f"اتحفظ «{obj.name}».")
        return redirect(here + f"#row{obj.pk}")
    rows = list(Model.objects.filter(group__in=spec["groups"]) if spec.get("groups") else Model.objects.all())
    if Model is RejectReason:   # safety first, then quality
        rows.sort(key=lambda r: (spec["groups"].index(r.group), r.order, r.pk))
    else:
        from django.db.models import Count
        counts = dict(Model.objects.annotate(n=Count("reports")).values_list("pk", "n"))
        for r in rows:
            r.used = counts.get(r.pk, 0)
    return render(request, "quality/suppliers/data.html", {
        "tab": tab, "spec": spec, "groups": [(g, t) for g, t in REASON_GROUPS if g in spec.get("groups", ())],
        "tabs": [(k, v["icon"], v["title"]) for k, v in LISTS.items()],
        "rows": [(r, [(k, label, getattr(r, k)) for k, label in spec["fields"]]) for r in rows],
    })


# ── «الإعدادات»: every settings page in one place ──────────────────────────────────────────────────────────────

def settings_hub(request):
    """«الإعدادات»: the settings pages in groups (quality, suppliers, complaints, users, security and system); a card
    shows only to people with its permission, and a group with no card for them is left out."""
    from . import alerts
    from .permissions import perm_map
    p = perm_map(request.user)
    if not p["settings"]:
        raise PermissionDenied
    complaints = reverse("complaint_settings")
    groups = [
        ("quality", "إعدادات الجودة", "🛡", "التقييمات والاعتماد والتقارير", [
            ("الفروع والبنود", "🏬", "الفروع وأنواعها ومكانها، والبنود ودرجاتها وطرق التقييم", reverse("setup"),
             p["setup"]),
            ("أنواع التقارير ومواعيدها", "🗂", "التقارير اللي بتتعمل، وآخر معاد لكل تقرير",
             reverse("setup") + "#rtype", p["rtypes"]["view"]),
            ("إعدادات الاعتماد", "✅", "المدد ومسار الطلب والتنبيهات والتصعيد", reverse("approval_settings"),
             p["approval_settings"]["view"]),
            ("أنواع الأسباب", "🧭", "أنواع أسباب المشاكل في الإجراء التصحيحي، والإدارة اللي يتبعتلها كل نوع",
             reverse("cause_types"), p["approval_settings"]["view"]),
            ("أهداف الفروع والأقسام", "🎯", "النسبة المطلوبة لكل فرع ولكل قسم", reverse("targets"),
             p["targets"]["view"]),
            ("التقرير الأسبوعي", "📊", "مين يوصله وإمتى، وعمله يدوي", reverse("digests"), p["digest"]["edit"]),
            ("التقرير الشهري للفروع", "🗓", "PDF لكل فرع كل شهر: مين يوصله وإمتى، وعمله يدوي", reverse("monthly"),
             p["digest"]["edit"]),
        ]),
        ("suppliers", "الموردين والاستلام", "🚚", "بيانات فحص الاستلام", [
            ("المنتجات", "📦", "المنتجات اللي بتتستلم ووحدتها", reverse("supplier_data") + "?tab=products",
             p["supplier_data"]["view"]),
            ("الموردين", "🚚", "الموردين وبيانات التواصل", reverse("supplier_data") + "?tab=suppliers",
             p["supplier_data"]["view"]),
            ("أسباب الرفض", "⛔", "أسباب سلامة الغذاء وأسباب الجودة", reverse("supplier_data") + "?tab=reasons",
             p["supplier_data"]["view"]),
            ("ملاحظات القبول", "📝", "الاختيارات اللي بتتعلّم مع القبول", reverse("supplier_data") + "?tab=accept",
             p["supplier_data"]["view"]),
        ]),
        ("complaints", "إعدادات الشكاوى", "💬", "كل القوائم اللي في شاشة الشكوى", [
            ("المشاكل والأسباب", "🧩", "نوع المشكلة وأسبابها والمسؤولين عنها", complaints + "?tab=types",
             p["complaint_data"]["view"]),
            ("المسؤولين والإدارات", "🏢", "كل مسؤول تبع أنهي إدارة، ومين يوصله إشعار الشكوى",
             complaints + "?tab=resp", p["complaint_data"]["view"]),
            ("طرق الطلب", "📞", "Hotline وطلبات وواتساب…", complaints + "?tab=channels",
             p["complaint_data"]["view"]),
            ("الإجراءات وردود العميل", "🤝", "الإجراء المتخذ، ورد العميل", complaints + "?tab=actions",
             p["complaint_data"]["view"]),
            ("أنواع التعويض", "🎁", "منتج بديل، رصيد محفظة، استرجاع نقدي…", complaints + "?tab=comp",
             p["complaint_data"]["view"]),
            ("تحليل الوقت", "🕒", "تقسيم اليوم والتاريخ في لوحة الشكاوى", complaints + "?tab=time",
             p["complaint_data"]["view"]),
            ("تنبيهات الشكاوى", "🔔", "كل تنبيه: شغال ولا لأ، مين يوصله ونصه", complaints + "?tab=alerts",
             p["complaint_data"]["view"]),
        ]),
        ("people", "إعدادات المستخدمين", "👥", "الحسابات والوظائف والصلاحيات", [
            ("المستخدمين", "👥", "الحسابات وفروع كل واحد وصلاحياته", reverse("users"), p["users"]["view"]),
            ("الوظائف والهيكل والصلاحيات", "🏢", "الوظائف وصلاحيات كل وظيفة والهيكل التنظيمي", reverse("org"),
             p["jobs"]["view"]),
            ("بديل الإجازات", "🔁", "مين بياخد خطوات الاعتماد بتاعة مين وقت الغياب", reverse("substitutes"),
             p["substitutes"]["view"]),
        ]),
        ("system", "الحماية والنظام", "🔒", "الدخول والسجلات والربط والجهاز", [
            ("الإعدادات العامة", "⚙", "الدرجات، أيام الإجازة، الزيارة الليلية، الصور، الموقع، الخطة وحدود الجهاز",
             reverse("general_settings"), p["general"]["view"]),
            ("التنبيهات", "🔔", "كل تنبيه في البرنامج: شغال ولا لأ، مين يوصله ونصه", reverse("alert_settings"),
             any(alerts.may(request.user, part["view"]) for part in alerts.parts())),
            ("الحماية وسجل الدخول", "🛡", "منع البرامج الآلية والشبكات الغريبة، ومين دخل من فين",
             reverse("security"), p["syslog"]["view"]),
            ("سجل النظام", "📜", "مين غيّر إيه في المستخدمين والصلاحيات والبنود والإعدادات، وإمتى", reverse("syslog"),
             p["syslog"]["view"]),
            ("مفاتيح الـAPI و MCP", "🔌", "الربط مع برامج تانية", reverse("api_docs"), p["api"]["view"]),
            # allowed to connect Claude but not to see the API keys: the same page, MCP part only
            ("ربط Claude (MCP) والـAPI", "🤖", "لينك الـMCP ومفاتيح API بصلاحياتك", reverse("api_docs") + "#mcp",
             p["mcp"] and not p["api"]["view"]),
            ("المحذوفات", "🗑", "التقارير اللي اتمسحت", reverse("trash"), p["trash"]["view"]),
            ("موارد الجهاز", "🖥", "المعالج والذاكرة والمساحة وحالة الخدمات", reverse("server"),
             p["server"]["view"]),
        ]),
    ]
    shown = [{"key": key, "title": title, "icon": icon, "help": help_, "cards": [c for c in cards if c[4]]}
             for key, title, icon, help_, cards in groups]
    return render(request, "quality/settings.html", {"groups": [g for g in shown if g["cards"]]})
