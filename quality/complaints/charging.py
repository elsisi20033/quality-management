"""«تحميل التعويض» on the complaint's page: who pays the compensation, changed after the complaint was sent (only by
«complaint_charge.edit»). The choices depend on the complaint:

- the cost centre of the department responsible; for «إرضاء العملاء» it is the same thing as «مش قادرين نتأكد منها», so
  only the second one is offered (Complaint.settle_charge);
- a branch, picked with the reason and which of the branch's managers asked;
- for a complaint about delivery: the delivery employee who pays it himself, instead of the branch, with the reason and
  who in delivery asked (driver_charge.py; the recording form offers it too);
- for a complaint about the call centre: its employee, instead of the branch, with the employee's code (agent_charge.py)."""
from django.contrib import messages
from django.utils import timezone

from ..models import CARE_CENTRE, CHARGE_CHOICES, EMPLOYEE_PAYERS, UNVERIFIED_LABEL, Branch, ComplaintResponsible
from . import agent_charge, alerts, driver_charge
from .drivers import name_key
from .followup import log
from .telling import charge_askers


# ── what the form offers ───────────────────────────────────────────────────────────────────────────────────────

def _employee_responsibles(c):
    """{payer: the responsibles of this complaint whose own employee may pay}: "driver" = delivery (الطيار، مشرف
    توصيل), "agent" = the call centre."""
    rows = ComplaintResponsible.objects.filter(name__in=c.all_responsibles).values_list("name", "asks_driver", "asks_agent")
    return {"driver": [name for name, driver, _ in rows if driver], "agent": [name for name, _, agent in rows if agent]}


def choices(c):
    """The payers offered for complaint `c`: [(key, label)]. The one already saved is always among them."""
    employees = _employee_responsibles(c)
    offered = {"dept", "branch", "care", c.charge_to}
    if c.department == CARE_CENTRE:
        offered.discard("dept")
    offered |= {payer for payer, names in employees.items() if names}
    # the problem of delivery or the call centre: its employee, not the branch
    if any(c.responsible in names for names in employees.values()) and c.charge_to != "branch":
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


def _keep_saved(groups, c, key):
    """The askers' `groups` [(title, [names])], with the name saved earlier for this payer (the list may have changed
    since)."""
    saved = c.charge_asked_by if c.charge_to == key else ""
    return groups if not saved or saved in driver_charge.names_in(groups) else [*groups, ("اتسجل قبل كده", [saved])]


def form_lists(c):
    """What the «تحميل التعويض» form shows for complaint `c`."""
    out = {"charges": choices(c), "charge_branches": branch_names(c),
           "charge_askers": _keep_saved(charge_askers(c.branch), c, "branch")}
    if "driver" in dict(out["charges"]):
        people = driver_charge.lists([c.branch])[c.branch_id]
        out.update(charge_drivers=driver_names(c, people["drivers"]),
                   driver_askers=_keep_saved(people["askers"], c, "driver"))
    if "agent" in dict(out["charges"]):
        agents = agent_charge.lists()
        out.update(charge_agents=agents["agents"], agent_askers=_keep_saved(agents["askers"], c, "agent"))
    return out


# ── saving it ──────────────────────────────────────────────────────────────────────────────────────────────────

def _typed(P, c, key):
    """The details of the payer `key` from the form: ({field: value}, what is wrong with them or "")."""
    text = lambda name, most: " ".join(P.get(name, "").split())[:most]
    out = {"charge_branch": "", "charge_driver": "", "charge_agent": "", "charge_agent_code": "",
           "charge_reason": "", "charge_asked_by": ""}
    if key == "branch":
        out.update(charge_branch=text("charge_branch", 120), charge_reason=text("charge_reason", 200),
                   charge_asked_by=P.get("charge_asked_by", "").strip())
        askers = driver_charge.names_in(_keep_saved(charge_askers(c.branch), c, key))
        if out["charge_branch"] not in branch_names(c) or out["charge_asked_by"] not in askers:
            return out, "اختار الفرع، ومين طلب التحميل عليه من القايمة."
        if not out["charge_reason"]:
            return out, "اكتب سبب التحميل على الفرع."
    if key in EMPLOYEE_PAYERS:
        saved = c.charge_asked_by if c.charge_to == key else ""
        details, wrong = driver_charge.typed(P, c.branch, saved) if key == "driver" else agent_charge.typed(P, saved)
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
            text += f" — السبب: {c.charge_reason}" + (f" — بطلب من: {c.charge_asked_by}" if c.charge_asked_by else "")
        log(c, user, text)
        alerts.send("charge", c, by=user, التحميل=c.charge_label)
    messages.success(request, "اتحفظ التحميل.")
