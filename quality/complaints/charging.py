"""«تحميل التعويض» on the complaint's page: who pays the compensation, changed after the complaint was sent (only by
«complaint_charge.edit»). The choices depend on the complaint:

- the cost centre of the department responsible; for «إرضاء العملاء» it is the same thing as «مش قادرين نتأكد منها», so
  only the second one is offered (Complaint.settle_charge);
- a branch, picked with the reason and which of the branch's managers asked;
- for a complaint about delivery: the delivery employee who pays it himself, instead of the branch, with the reason and
  which delivery supervisor of the branch asked. It isn't counted in the compensation paid (models: company_paid)."""
from collections import Counter

from django.contrib import messages
from django.utils import timezone

from ..models import CARE_CENTRE, CHARGE_CHOICES, UNVERIFIED_LABEL, Branch, Complaint, ComplaintResponsible
from ..permissions import DEPT_PREFIX
from . import alerts
from .drivers import name_key
from .followup import log
from .telling import _people, charge_askers, full_name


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


def driver_names(c):
    """The delivery employees known in the complaint's branch, from its complaints (they have no accounts): each once,
    with the spelling used most. This complaint's own driver comes first."""
    spellings = {}
    for name in Complaint.objects.filter(branch=c.branch_id).exclude(driver="").order_by().values_list("driver", flat=True):
        spellings.setdefault(name_key(name), Counter())[" ".join(name.split())] += 1
    spellings.pop(name_key(c.driver), None)
    others = sorted(found.most_common(1)[0][0] for found in spellings.values())
    return ([c.driver] if c.driver else []) + others


def delivery_supervisors(c):
    """Names of the delivery people of the complaint's own branch; when it has none, the delivery managers who see it."""
    departments = {r.department for r in _delivery_responsibles(c) if r.department}
    people = {u.pk: u for d in departments for u in _people([f"{DEPT_PREFIX}{d.pk}"], c.branch, "complaint.view")}
    # whose own branches (chosen on their user page) have this one, even when their job sees every branch
    in_branch = [u for u in people.values() if u.profile.branches.filter(pk=c.branch_id).exists()]
    return sorted({full_name(u) for u in in_branch or people.values()})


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
        out.update(charge_drivers=driver_names(c),
                   driver_askers=_keep_saved(delivery_supervisors(c), c, "driver"))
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
        out.update(charge_driver=text("charge_driver", 120), charge_reason=text("driver_reason", 200),
                   charge_asked_by=P.get("driver_asked_by", "").strip())
        if not out["charge_driver"]:
            return out, "اختار موظف الدليفري اللي هيتحمّل التعويض."
        if out["charge_asked_by"] not in _keep_saved(delivery_supervisors(c), c, key):
            return out, "اختار مشرف الدليفري اللي طلب التحميل من القايمة."
        if not out["charge_reason"]:
            return out, "اكتب سبب التحميل على الموظف."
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
