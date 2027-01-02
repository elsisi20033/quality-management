"""«سجل النظام»: who changed the system's setup and people, and when — users, jobs and permissions, branches, items,
rating scales, report types, approval and weekly-report settings, supplier lists, API keys, plus reports moved to
the trash, restored or deleted for good. What changes inside a report stays in its own log (EvaluationChange).

Every save / delete of the models in TRACKED is caught by signals; the person is the one making the current request
(set by AuditMiddleware), or blank for a script run on the server. Several saves of one thing in one request (a
user and their profile and branches) become one entry. Saves through queryset.update() aren't seen."""
import contextvars
import datetime
import json
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.paginator import Paginator
from django.db.models import Q
from django.db.models.signals import m2m_changed, post_delete, post_save, pre_save
from django.shortcuts import render
from django.utils import timezone

from .permissions import require

_ctx = contextvars.ContextVar("audit_request", default=None)

YES, NO, EMPTY = "أيوه", "لأ", "—"
# fields saved by the system itself (not a person's change) or that mean nothing to read
SKIP = {"id", "last_login", "date_joined", "last_seen", "last_opened", "activity", "updated_at", "updated_by", "created_at",
        "last_used_at", "uses", "key_hash", "prefix", "created_by", "builtin", "missed_sent", "planned_by",
        "session_key"}
SECRET = {"password", "api_key", "gemini_key", "groq_key"}   # that it changed is written, never what it is
FALLBACK_LABELS = {"order": "الترتيب", "username": "اسم الدخول", "first_name": "الاسم", "last_name": "اسم العائلة",
                   "email": "الإيميل", "is_active": "الحساب شغال", "is_superuser": "مدير نظام كامل",
                   "is_staff": "يدخل لوحة Django", "password": "كلمة السر", "key": "الكود", "routes": "مين يتبلغ في التقرير ده بس",
                   "escalations": "التصعيد", "due_days": "أيام المعاد",
                   "kinds": "التقارير", "roles": "الوظائف اللي يوصلها", "default_for": "افتراضية لتقارير",
                   "deleted_at": "في المحذوفات", "group": "المجموعة", "flag": "يلزم تعويض / ليه تكلفة"}


class AuditMiddleware:
    """Remembers who is making the request, for the signals below."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        token = _ctx.set({"request": request, "entries": {}})
        try:
            return self.get_response(request)
        finally:
            _ctx.reset(token)


def request_state():
    """This request's shared notes (None outside a request): «المحذوفات» keeps its own there too."""
    return _ctx.get()


def current_user():
    """(user, name) of whoever is making the request; (None, "") for a script run on the server."""
    return _who()


def _who():
    state = _ctx.get()
    user = getattr(state["request"], "user", None) if state else None
    if user is not None and user.is_authenticated:
        return user, (user.get_full_name() or user.username)
    return None, ""


# ── what is tracked ────────────────────────────────────────────────────────────────────────────────────────────

def _models():
    from . import models as m
    User = get_user_model()
    # model: (area, label, options). fields = only these; deletes_only = no adds or edits;
    # no_add = rows the app makes by itself when a page is opened
    return {
        User: ("users", "مستخدم", {"fields": ("username", "first_name", "last_name", "email", "is_active",
                                              "is_superuser", "is_staff", "password")}),
        m.Profile: ("users", "مستخدم", {}),
        m.Passkey: ("users", "جهاز بيدخل بالبصمة", {"fields": ("user", "device")}),
        m.Role: ("jobs", "وظيفة", {}),
        m.Department: ("jobs", "إدارة", {}),
        m.Branch: ("branches", "فرع", {}),
        m.Item: ("items", "بند", {}),
        m.ItemScope: ("items", "درجة بند لنوع فرع", {}),
        m.RatingScale: ("items", "طريقة تقييم", {}),
        m.ReportType: ("rtypes", "نوع تقرير", {}),
        m.Target: ("targets", "هدف", {}),
        m.ApprovalPolicy: ("approval_settings", "إعدادات الاعتماد", {"no_add": True}),
        m.DigestSettings: ("digest", "إعدادات التقرير الأسبوعي", {"no_add": True}),
        m.MonthlySettings: ("digest", "إعدادات التقرير الشهري", {"no_add": True}),
        m.EarlySettings: ("early", "إعدادات الإنذار المبكر", {"no_add": True}),
        m.AbsentSettings: ("users", "إعدادات الحسابات الغايبة", {"no_add": True}),
        m.GuideSettings: ("guide_settings", "إعدادات فيديوهات الشرح", {"no_add": True}),
        m.GuideVideo: ("guide_settings", "فيديو شرح", {}),
        m.ClaimSettings: ("claim_settings", "إعدادات البلاغات", {"no_add": True}),
        m.ClaimPolicy: ("claim_settings", "خطوات اعتماد البلاغات", {"no_add": True}),
        m.ClaimStaffProblem: ("claim_settings", "نوع مشكلة عمالة (البلاغات)", {}),
        m.MaintenanceType: ("claim_settings", "نوع صيانة", {}),
        m.ClaimUrgency: ("claim_settings", "درجة استعجال (البلاغات)", {}),
        m.Product: ("supplier_data", "منتج", {}),
        m.Supplier: ("supplier_data", "مورد", {}),
        m.RejectReason: ("supplier_data", "سبب رفض / ملاحظة قبول", {}),
        m.BakeryRound: ("bakery_settings", "ميعاد أوردر عيش", {}),
        m.BreadGroup: ("bakery_settings", "مجموعة عيش", {}),
        m.BreadType: ("bakery_settings", "نوع عيش", {}),
        m.BreadStanding: ("bakery_settings", "كمية في جدول العيش الثابت", {}),
        m.BakerySettings: ("bakery_settings", "إعدادات أوردرات العيش", {"no_add": True}),
        m.MenuProduct: ("stockout_settings", "منتج في المنيو", {}),
        m.ProductGroup: ("stockout_settings", "مجموعة منتجات", {}),
        m.StockoutSettings: ("stockout_settings", "إعدادات لاست المنتجات", {"no_add": True}),
        m.Stockout: ("stockout", "تبليغ منتج خلصان", {"deletes_only": True}),
        m.StoppageReason: ("stoppage_settings", "سبب توقف", {}),
        m.StoppageSettings: ("stoppage_settings", "إعدادات توقف العمل", {"no_add": True}),
        # its changes too: they change how long a place was stopped
        m.Stoppage: ("stoppage", "توقف عن العمل", {}),
        m.ComplaintOption: ("complaint_data", "اختيار في الشكاوى", {}),
        m.ComplaintType: ("complaint_data", "نوع مشكلة (شكاوى)", {}),
        m.ComplaintCause: ("complaint_data", "سبب أولي (شكاوى)", {}),
        m.ComplaintResponsible: ("complaint_data", "مسؤول (شكاوى)", {}),
        m.ComplaintTimeSettings: ("complaint_data", "إعدادات تحليل وقت الشكاوى", {"no_add": True}),
        m.Complaint: ("complaint", "شكوى عميل", {"deletes_only": True}),
        m.LegalCase: ("legal", "محضر", {"deletes_only": True}),
        m.LegalPenalty: ("legal_data", "عقوبة (المحاضر)", {}),
        m.LegalEnding: ("legal_data", "نهاية حكم من غير عقوبة (المحاضر)", {}),
        m.ApiToken: ("api", "مفتاح API", {"fields": ("name", "user", "active")}),
        m.SecuritySettings: ("syslog", "إعدادات الحماية", {"no_add": True}),
        m.AlertSetting: ("syslog", "إعداد تنبيه", {}),
        m.HrSettings: ("general", "إعدادات الربط مع الـHR", {"no_add": True}),
        m.SpellingSettings: ("general", "إعدادات تصحيح الكتابة", {"no_add": True}),
        m.GeneralSettings: ("general", "الإعدادات العامة", {"no_add": True}),
        # only moving to / from the trash (always saved with update_fields), so ordinary saves cost nothing
        m.Evaluation: ("trash", "تقرير", {"fields": ("deleted_at",), "no_add": True, "update_fields_only": True}),
        m.SupplierReport: ("supplier", "تقييم مورد", {"deletes_only": True}),
    }


def _spec(sender):
    return _models().get(sender)


def _fields(model, opts):
    names = opts.get("fields")
    out = []
    for f in model._meta.concrete_fields:
        if f.name in SKIP or (names and f.name not in names):
            continue
        if model.__name__ == "Profile" and f.name == "user":
            continue
        out.append(f)
    return out


def _snapshot(instance, fields):
    return {f.name: f.value_from_object(instance) for f in fields}


# ── how a value reads ──────────────────────────────────────────────────────────────────────────────────────────

def _label(model, f):
    v = str(f.verbose_name)
    return FALLBACK_LABELS.get(f.name, v) if v == f.name.replace("_", " ") else v


def _cap_label(code):
    from .permissions import ACTION_LABELS, AREA_LABELS, EXTRAS
    extras = {c: label for c, label, _ in EXTRAS}
    if code in extras:
        return extras[code]
    head, _, action = code.rpartition(".")
    if head.startswith("report."):
        from .models import report_label
        part = report_label(head[7:]) or head[7:]
    else:
        part = AREA_LABELS.get(head, head)
    return f"{part}: {ACTION_LABELS.get(action, action)}"


def _kind_label(key):
    from .models import report_label
    return report_label(key) or key


def _text(f, value):
    if f.name in SECRET:
        return "••••"
    if value is None or value == "" or value == []:
        return EMPTY
    if isinstance(value, bool):
        return YES if value else NO
    if f.is_relation:
        target = f.related_model.objects.filter(pk=value).first()
        return str(target) if target else f"#{value}"
    if f.choices:
        return str(dict(f.flatchoices).get(value, value))
    if f.name == "kind":
        return _kind_label(value)
    if f.name == "role":
        from .permissions import role_name
        return role_name(value) or value
    if f.name == "deleted_at":
        return YES
    if isinstance(value, Decimal):
        return f"{value.normalize():f}"
    if isinstance(value, datetime.datetime):
        return timezone.localtime(value).strftime("%Y-%m-%d %H:%M")
    if isinstance(value, (datetime.date, datetime.time)):
        return value.strftime("%H:%M") if isinstance(value, datetime.time) else value.isoformat()
    if isinstance(value, list) and f.name == "kinds":
        return "، ".join(_kind_label(k) for k in value)
    if isinstance(value, list) and f.name in ("roles", "branch_roles"):
        from .permissions import role_name
        return "، ".join(role_name(r) or r for r in value)
    if isinstance(value, list) and f.name == "due_days":
        from .models import WEEKDAYS
        return "، ".join(WEEKDAYS[d] for d in value if isinstance(d, int) and 0 <= d < 7)
    if isinstance(value, (list, dict)):
        text = json.dumps(value, ensure_ascii=False)
        return text if len(text) <= 300 else text[:297] + "…"
    return str(value)


def _diff(model, fields, old, new):
    out = []
    for f in fields:
        a, b = old.get(f.name), new.get(f.name)
        if a == b or (a in (None, "") and b in (None, "")):
            continue
        if f.name in SECRET:
            out.append({"field": _label(model, f), "old": "", "new": "اتغيرت"})
        elif f.name == "caps" and (isinstance(a, list) or isinstance(b, list)):
            if model.__name__ == "Profile" and (a is None or b is None):   # the job's <-> ticked one by one
                out.append({"field": _label(model, f), "old": "صلاحيات الوظيفة" if a is None else "مخصصة",
                            "new": "صلاحيات الوظيفة" if b is None else "مخصصة"})
            a, b = set(a or ()), set(b or ())
            if a != b:
                out.append({"field": _label(model, f), "added": sorted(_cap_label(c) for c in b - a),
                            "removed": sorted(_cap_label(c) for c in a - b)})
        elif model.__name__ == "Evaluation" and f.name == "deleted_at":
            continue   # the action says it
        else:
            out.append({"field": _label(model, f), "old": _text(f, a), "new": _text(f, b)})
    return out


# ── writing entries ────────────────────────────────────────────────────────────────────────────────────────────

def _target(instance):
    """(model, object_id, object_label) to file the change under: a profile goes under its user."""
    name = type(instance).__name__
    if name == "Profile":
        u = instance.user
        return get_user_model(), str(u.pk), u.get_full_name() or u.username
    if name == "Evaluation":
        return type(instance), str(instance.pk), f"{_kind_label(instance.kind)} — {instance.branch} — {instance.date}"
    if name == "SupplierReport":
        return type(instance), str(instance.pk), f"{instance.supplier_name} — {instance.product_name} ({instance.date})"
    if name == "ApprovalPolicy":
        return type(instance), str(instance.pk), _kind_label(instance.kind)
    if name == "DigestSettings":
        return type(instance), str(instance.pk), "التقرير الأسبوعي"
    if name == "MonthlySettings":
        return type(instance), str(instance.pk), "التقرير الشهري"
    if name == "Role":
        return type(instance), str(instance.pk), instance.name
    if name == "GeneralSettings":
        return type(instance), str(instance.pk), "الإعدادات العامة"
    if name == "AlertSetting":
        from .alerts import alert
        try:
            return type(instance), str(instance.pk), f"تنبيه «{alert(instance.key).name}»"
        except KeyError:
            return type(instance), str(instance.pk), instance.key
    return type(instance), str(instance.pk), str(instance)[:300]


def record(instance, action, changes):
    """Add `changes` to this request's entry for the object (merging repeated saves), or write a new entry."""
    from .models import AuditEntry
    spec = _spec(type(instance))
    model, oid, olabel = _target(instance)
    area, label, _ = _spec(model) or spec
    state = _ctx.get()
    key = (model.__name__, oid)
    entry = state["entries"].get(key) if state else None
    if entry is not None and AuditEntry.objects.filter(pk=entry.pk).exists():   # (not rolled back)
        if action == "delete":
            entry.action = "delete"
        seen = {c["field"]: c for c in entry.changes}
        for c in changes:
            if c["field"] in seen and "new" in c:
                seen[c["field"]]["new"] = c["new"]   # changed twice in one request: first old, last new
            elif c["field"] not in seen:
                entry.changes.append(c)
        if entry.action == "add":   # a new thing: just what it was made with
            entry.changes = [dict(c, old="") if "old" in c else c for c in entry.changes
                             if c.get("new") not in (EMPTY, NO, "اتغيرت")]
        entry.object_label = olabel or entry.object_label
        entry.save(update_fields=["action", "changes", "object_label"])
        return entry
    if action == "edit" and not changes:
        return None
    user, who = _who()
    entry = AuditEntry.objects.create(user=user, user_label=who, action=action, area=area, model=label,
                                      object_id=oid, object_label=olabel[:300], changes=changes)
    if state is not None:
        state["entries"][key] = entry
    return entry


def note(area, model, label, text):
    """An entry for a change made without saving objects one by one (e.g. a new order)."""
    from .models import AuditEntry
    user, who = _who()
    return AuditEntry.objects.create(user=user, user_label=who, action="edit", area=area, model=model,
                                     object_label=label, changes=[{"field": "", "old": "", "new": text}])


def _pre_save(sender, instance, raw=False, update_fields=None, **kwargs):
    spec = _spec(sender)
    if spec is None or raw:
        return
    fields = _fields(sender, spec[2])
    if update_fields is None and spec[2].get("update_fields_only"):
        fields = []
    if update_fields is not None:
        fields = [f for f in fields if f.name in update_fields]
    instance._audit_fields = fields
    instance._audit_old = None
    if fields and instance.pk and not instance._state.adding:
        old = sender._base_manager.filter(pk=instance.pk).first()
        instance._audit_old = _snapshot(old, fields) if old is not None else None


def _post_save(sender, instance, created=False, raw=False, **kwargs):
    spec = _spec(sender)
    if spec is None or raw:
        return
    opts = spec[2]
    if opts.get("deletes_only"):
        return
    fields = getattr(instance, "_audit_fields", None)
    if fields is None:
        return
    new = _snapshot(instance, fields)
    if created:
        if opts.get("no_add"):
            return
        # what it was added with, leaving out what's left as the default (a new user's profile and branches go on
        # the user's entry)
        defaults = {f.name: f.get_default() for f in fields if f.has_default() and not f.choices
                    and f.name not in ("role", "kind")}
        shown = [f for f in fields if f.name not in defaults or new[f.name] != defaults[f.name]]
        changes = [dict(c, old="") if "old" in c else c for c in _diff(sender, shown, {}, new)
                   if c.get("new") not in (EMPTY, NO, "اتغيرت") and (c.get("added") or "added" not in c)]
        record(instance, "add", changes)
        return
    old = getattr(instance, "_audit_old", None)
    if old is None:
        return
    changes = _diff(sender, fields, old, new)
    action = "edit"
    if sender.__name__ == "Evaluation" and "deleted_at" in new and bool(old.get("deleted_at")) != bool(new["deleted_at"]):
        action = "delete" if new["deleted_at"] else "restore"
        changes = [{"field": "", "old": "", "new": "اتنقل للمحذوفات" if new["deleted_at"] else "اترجّع من المحذوفات"}]
    elif sender.__name__ == "Evaluation":
        return
    if changes or action != "edit":
        record(instance, action, changes)


def _post_delete(sender, instance, **kwargs):
    spec = _spec(sender)
    if spec is None or sender.__name__ == "Profile":
        return   # a profile goes with its user, whose deletion is logged
    note = []
    if sender.__name__ == "Evaluation":
        note = [{"field": "", "old": "", "new": "اتمسح نهائي"}]
    try:
        record(instance, "delete", note)
    except Exception:   # a related row already gone in a cascade: still log it under its id
        from .models import AuditEntry
        user, who = _who()
        AuditEntry.objects.create(user=user, user_label=who, action="delete", area=spec[0], model=spec[1],
                                  object_id=str(instance.pk), object_label=f"#{instance.pk}", changes=note)


def _branches_changed(sender, instance, action, pk_set, reverse=False, **kwargs):
    from .models import Branch, Profile
    if reverse or not isinstance(instance, Profile):
        return
    if action == "pre_clear":
        instance._audit_branches = set(instance.branches.values_list("pk", flat=True))
        return
    if action not in ("post_add", "post_remove", "post_clear"):
        return
    if action == "post_clear":
        removed, added = getattr(instance, "_audit_branches", set()), set()
    else:
        added, removed = (pk_set or set(), set()) if action == "post_add" else (set(), pk_set or set())
    if not added and not removed:
        return
    names = dict(Branch.objects.filter(pk__in=added | removed).values_list("pk", "name"))
    state = _ctx.get()
    model, oid, _ = _target(instance)
    entry = state["entries"].get((model.__name__, oid)) if state else None
    row = next((c for c in entry.changes if c.get("field") == "الفروع"), None) if entry else None
    if row is None:
        row = {"field": "الفروع", "added": [], "removed": []}
        if entry is None:
            entry = record(instance, "edit", [row])
            return
        entry.changes.append(row)
    for pk in added:
        n = names.get(pk, f"#{pk}")
        (row["removed"].remove(n) if n in row["removed"] else row["added"].append(n))
    for pk in removed:
        n = names.get(pk, f"#{pk}")
        (row["added"].remove(n) if n in row["added"] else row["removed"].append(n))
    entry.changes = [c for c in entry.changes if c.get("field") != "الفروع" or c["added"] or c["removed"]]
    entry.save(update_fields=["changes"])


def connect():
    from .models import Profile
    for model in _models():
        uid = f"audit_{model._meta.label}"
        pre_save.connect(_pre_save, sender=model, dispatch_uid=uid + "_pre")
        post_save.connect(_post_save, sender=model, dispatch_uid=uid + "_post")
        post_delete.connect(_post_delete, sender=model, dispatch_uid=uid + "_del")
    m2m_changed.connect(_branches_changed, sender=Profile.branches.through, dispatch_uid="audit_profile_branches")


# ── the page ───────────────────────────────────────────────────────────────────────────────────────────────────

PER_PAGE = 30   # what a phone can scroll through


@require("syslog.view")
def log_page(request):
    from .models import AuditEntry
    from .permissions import AREA_LABELS
    rows = AuditEntry.objects.all()
    area, who, q = request.GET.get("area", ""), request.GET.get("user", ""), request.GET.get("q", "").strip()
    since, until = request.GET.get("from", ""), request.GET.get("to", "")
    if area:
        rows = rows.filter(area=area)
    if who == "server":
        rows = rows.filter(user__isnull=True, user_label="")
    elif who.isdigit():
        rows = rows.filter(user_id=int(who))
    if q:
        rows = rows.filter(Q(object_label__icontains=q) | Q(model__icontains=q) | Q(user_label__icontains=q))
    try:
        if since:
            rows = rows.filter(at__date__gte=datetime.date.fromisoformat(since))
        if until:
            rows = rows.filter(at__date__lte=datetime.date.fromisoformat(until))
    except ValueError:
        pass
    page = Paginator(rows.select_related("user"), PER_PAGE).get_page(request.GET.get("page"))
    used_areas = AuditEntry.objects.values_list("area", flat=True).distinct()
    people = (get_user_model().objects.filter(pk__in=AuditEntry.objects.exclude(user=None).values("user"))
              .order_by("first_name", "username"))
    for e in page.object_list:
        e.area_label = AREA_LABELS.get(e.area, e.area)
    query = request.GET.copy()
    query.pop("page", None)
    return render(request, "quality/syslog.html", {
        "page": page, "areas": sorted({(a, AREA_LABELS.get(a, a)) for a in used_areas}, key=lambda x: x[1]),
        "people": people,
        "f": {"area": area, "user": who, "q": q, "from": since, "to": until}, "query": query.urlencode(),
    })
