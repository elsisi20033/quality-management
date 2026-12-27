"""«تحميل التعويض» on the complaint's page: who pays the compensation, changed after the complaint was sent (only by
«complaint_charge.edit»). The choices depend on the complaint:

- the cost centre of the department responsible; for «إرضاء العملاء» it is the same thing as «مش قادرين نتأكد منها», so
  only the second one is offered (Complaint.settle_charge);
- a branch, picked with the reason and which of the branch's managers asked;
- for a complaint about delivery: the delivery employee who pays it himself, instead of the branch, with the reason and
  which delivery supervisor of the branch asked (driver_charge.py; the recording form offers it too)."""
from django.contrib import messages
from django.utils import timezone

from ..models import CARE_CENTRE, CHARGE_CHOICES, UNVERIFIED_LABEL, Branch, ComplaintResponsible
from . import alerts, driver_charge
from .drivers import name_key
from .followup import log
from .telling import charge_askers


# ── what the form offers ───────────────────────────────────────────────────────────────────────────────────────

def _delivery_responsibles(c):
    """The responsibles of this complaint who are asked for a driver's name (الطيار، مشرف توصيل)."""
    return list(ComplaintResponsible.objects.filter(name__in=c.all_responsibles, asks_driver=True)
                .select_related("department"))


def choices(c):
    """The payers offered for complaint `c`: [(key, label)]. The one already saved is always among them."""
    delivery = [r.name for r in _delivery_responsibles(c)]
    offered = {"dept", "branch", "care", c.charge_to}
    if c.department == CARE_CENTRE:
        offered.discard("dept")
    if delivery:
        offered.add("driver")
    if c.responsible in delivery and c.charge_to != "branch":   # delivery's problem: its employee, not the branch
        offered.discard("branch")
    labels = {**dict(CHARGE_CHOICES), "dept": f"تحميل على مركز تكلفة {c.department or 'الإدارة المسؤولة'}",
              "care": f"{CARE_CENTRE} (أو مش قادرين نتأكد منها)"}
    return [(key, labels[key]) for key, _ in CHARGE_CHOICES if key in offered]


def branch_names(c):
    names = set(Branch.objects.filter(active=True, type="sales").values_list("name", flat=True))
    return sorted(names | {c.charge_branch} - {""})


def driver_names(c, known):
    """The delivery employees `known` in the complaint's branch, with this complaint's own driver first."""
    return ([c.driver] if c.driver else []) + [n for n in known if name_key(n) != name_key(c.driver)]


def _keep_saved(names, c, key):
    """`names`, with the name saved earlier for this payer (the list may have changed since)."""
    saved = c.charge_asked_by if c.charge_to == key else ""
    return names if not saved or saved in names else [*names, saved]


def form_lists(c):
    """What the «تحميل التعويض» form shows for complaint `c`."""
    groups = charge_askers(c.branch)
    named = [n for _, names in groups for n in names]
    if len(_keep_saved(named, c, "branch")) > len(named):
        groups.append(("اتسجل قبل كده", [c.charge_asked_by]))
    out = {"charges": choices(c), "charge_branches": branch_names(c), "charge_askers": groups}
    if "driver" in dict(out["charges"]):
        people = driver_charge.lists([c.branch])[c.branch_id]
        out.update(charge_drivers=driver_names(c, people["drivers"]),
                   driver_askers=_keep_saved(people["askers"], c, "driver"))
    return out


# ── saving it ──────────────────────────────────────────────────────────────────────────────────────────────────

def _typed(P, c, key):
    """The details of the payer `key` from the form: ({field: value}, what is wrong with them or "")."""
    text = lambda name, most: " ".join(P.get(name, "").split())[:most]
    out = {"charge_branch": "", "charge_driver": "", "charge_reason": "", "charge_asked_by": ""}
    if key == "branch":
        out.update(charge_branch=text("charge_branch", 120), charge_reason=text("charge_reason", 200),
                   charge_asked_by=P.get("charge_asked_by", "").strip())
        askers = _keep_saved([n for _, names in charge_askers(c.branch) for n in names], c, key)
        if out["charge_branch"] not in branch_names(c) or out["charge_asked_by"] not in askers:
            return out, "اختار الفرع، ومين طلب التحميل عليه من القايمة."
        if not out["charge_reason"]:
            return out, "اكتب سبب التحميل على الفرع."
    if key == "driver":
        details, wrong = driver_charge.typed(P, c.branch, c.charge_asked_by if c.charge_to == "driver" else "")
        return {**out, **details}, wrong[0][1] if wrong else ""
    return out, ""


def save_charge(request, c):
    """«التعويض يتحمّل على» and «الشكوى تنبيه», from the complaint page (`c` is locked)."""
    P, user = request.POST, request.user
    key, warning = P.get("charge_to", "dept"), bool(P.get("warning"))
    if c.department == CARE_CENTRE and key == "dept":   # an older page still open: the same thing
        key = "care"
    if key not in dict(choices(c)):
        messages.error(request, "اختيار مش صح.")
        return
    details, wrong = _typed(P, c, key)
    if wrong:
        messages.error(request, wrong)
        return
    # customer satisfaction pays = it couldn't be verified
    new = {"verified": "no" if key == "care" else ("" if c.verified == "no" else c.verified),
           "charge_to": key, "warning": warning, **details}
    if all(getattr(c, field) == value for field, value in new.items()):
        messages.info(request, "مفيش تغيير.")
        return
    old_verified, old_label, old_warning = c.verified, c.charge_label, c.warning
    for field, value in new.items():
        setattr(c, field, value)
    c.charge_by, c.charge_at = user, timezone.now()
    c.save(update_fields=[*new, "charge_by", "charge_at", "updated_at"])
    if c.verified != old_verified:
        log(c, user, UNVERIFIED_LABEL if c.unverified else "الشكوى بقت متحمّلة (مش ترضية عميل)")
    if warning != old_warning:
        log(c, user, "الشكوى بقت تنبيه" if warning else "الشكوى مبقتش تنبيه")
    if c.charge_label != old_label or c.charge_reason:
        text = f"التعويض اتحمّل على: {c.charge_label}"
        if c.charge_reason:
            text += f" — السبب: {c.charge_reason} — بطلب من: {c.charge_asked_by}"
        log(c, user, text)
        alerts.send("charge", c, by=user, التحميل=c.charge_label)
    messages.success(request, "اتحفظ التحميل.")
