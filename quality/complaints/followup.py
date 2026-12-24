"""What happens to a complaint after it was sent, besides the feedback call:

- «التعويض يتحمّل على» and «الشكوى تنبيه», chosen when the complaint is recorded: the cost centre of the department
  responsible, or «إرضاء العملاء» when it couldn't be verified («ترضية عميل — شكوى غير مؤكدة», kept off the
  branch's count). Afterwards only the call-centre manager and supervisors («complaint_charge.edit») change it,
  and only they can put it on a branch (picked from the branches, with the reason and who asked, picked from
  the branch's managers, the operations managers and the sector managers).
- سلامة الغذاء: every quality supervisor («complaint_safety.edit») hears of it; one takes it, picks what they did and
  says whether the problem is still there. Still there = the branch writes a corrective action.

Every change is a line in the complaint's log (ComplaintEvent) and sends its alert (alerts.py: who gets it is set
in «التنبيهات»)."""
from django.contrib import messages
from django.utils import timezone

from ..models import CHARGE_CHOICES, UNVERIFIED_LABEL, Branch, ComplaintEvent
from ..permissions import can
from .common import options
from .telling import charge_askers
from . import alerts


def log(c, user, text):
    ComplaintEvent.objects.create(complaint=c, user=user, text=text[:300])


def _name(user):
    return user.get_full_name() or user.username


# ── who pays the compensation ──────────────────────────────────────────────────────────────────────────────────

def save_charge(request, c):
    """«التعويض يتحمّل على» and «الشكوى تنبيه», from the complaint page."""
    P, user = request.POST, request.user
    charge_to, warning = P.get("charge_to", "dept"), bool(P.get("warning"))
    if charge_to not in dict(CHARGE_CHOICES):
        messages.error(request, "اختيار مش صح.")
        return
    # customer satisfaction pays = it couldn't be verified
    verified = "no" if charge_to == "care" else ("" if c.verified == "no" else c.verified)
    branch = reason = asked = ""
    if charge_to == "branch":
        branch, reason = P.get("charge_branch", "").strip(), P.get("charge_reason", "").strip()[:200]
        asked = P.get("charge_asked_by", "").strip()
        # both are picked from lists (a value already saved stays allowed even if the list has changed since)
        branches = set(Branch.objects.filter(active=True, type="sales").values_list("name", flat=True))
        askers = {n for _, names in charge_askers(c.branch) for n in names}
        if branch not in branches | {c.charge_branch} - {""} or asked not in askers | {c.charge_asked_by} - {""}:
            messages.error(request, "اختار الفرع، ومين طلب التحميل عليه من القايمة.")
            return
        if not reason:
            messages.error(request, "اكتب سبب التحميل على الفرع.")
            return
    before = (c.verified, c.charge_to, c.charge_branch, c.charge_reason, c.charge_asked_by, c.warning)
    if before == (verified, charge_to, branch, reason, asked, warning):
        messages.info(request, "مفيش تغيير.")
        return
    old_verified, old_label, old_warning = c.verified, c.charge_label, c.warning
    c.verified, c.charge_to, c.warning = verified, charge_to, warning
    c.charge_branch, c.charge_reason, c.charge_asked_by = branch, reason, asked
    c.charge_by, c.charge_at = user, timezone.now()
    c.save(update_fields=["verified", "charge_to", "charge_branch", "charge_reason", "charge_asked_by",
                          "charge_by", "charge_at", "warning", "updated_at"])
    if verified != old_verified:
        log(c, user, UNVERIFIED_LABEL if verified == "no" else "الشكوى بقت متحمّلة (مش ترضية عميل)")
    if warning != old_warning:
        log(c, user, "الشكوى بقت تنبيه" if warning else "الشكوى مبقتش تنبيه")
    if c.charge_label != old_label or charge_to == "branch":
        text = f"التعويض اتحمّل على: {c.charge_label}"
        if charge_to == "branch":
            text += f" — السبب: {reason} — بطلب من: {asked}"
        log(c, user, text)
        alerts.send("charge", c, by=user, التحميل=c.charge_label)
    messages.success(request, "اتحفظ التحميل.")


# ── who hears of it ────────────────────────────────────────────────────────────────────────────────────────────

def told_names(c):
    """Who was told of the new complaint, for the page after saving."""
    return alerts.told_names(c)


def ready_for_feedback(c, by):
    """Once nothing else is waited for (the quality supervisor, the branch's corrective action), the follow-up team
    («قسم الفيدباك والمتابعة») hears the complaint waits for their call."""
    if c.stage[0] == "feedback":
        tell_feedback(c, by)


def tell_feedback(c, by):
    """The follow-up team hears that a complaint waits for their call."""
    alerts.send("feedback", c, by=by)


# ── the food-safety pool ───────────────────────────────────────────────────────────────────────────────────────

def may_safety(user, c):
    return c.safety and can(user, "complaint_safety.edit")


def _take(c, user, now):
    """Makes complaint `c` this person's; False when someone else took it at the same moment."""
    if not type(c).objects.filter(pk=c.pk, safety_by=None).update(safety_by=user, safety_taken_at=now,
                                                                  updated_at=now):
        return False
    c.safety_by, c.safety_taken_at = user, now
    return True


def take_safety(request, c):
    """A quality supervisor takes a food-safety complaint: it's theirs, and the others see who has it."""
    user = request.user
    if c.safety_by_id and c.safety_by_id != user.pk:
        messages.error(request, f"الشكوى دي خدها {_name(c.safety_by)} قبلك.")
        return
    if not c.safety_by_id:
        if not _take(c, user, timezone.now()):
            messages.error(request, "الشكوى دي خدها حد تاني قبلك دلوقتي.")
            return
        log(c, user, "خد متابعة سلامة الغذاء")
        alerts.send("safety_taken", c, by=user, الاسم=_name(user))
        messages.success(request, "الشكوى بقت معاك.")


def save_safety(request, c):
    """What the quality supervisor did, and whether the problem is still there (then the branch owes a corrective
    action)."""
    P, user = request.POST, request.user
    if c.safety_by_id and c.safety_by_id != user.pk:
        messages.error(request, f"الشكوى دي مع {_name(c.safety_by)}.")
        return
    action, state = P.get("safety_action", ""), P.get("safety_open", "")
    if action not in options("safety", c.safety_action) or state not in ("1", "0"):
        messages.error(request, "اختار الإجراء، والمشكلة قائمة ولا لأ.")
        return
    now, still = timezone.now(), state == "1"
    if not c.safety_by_id and not _take(c, user, now):
        messages.error(request, "الشكوى دي خدها حد تاني قبلك دلوقتي.")
        return
    c.safety_action, c.safety_open, c.safety_note, c.safety_at = action, still, P.get("safety_note", "").strip(), now
    fields = ["safety_action", "safety_open", "safety_note", "safety_at",
              "updated_at"]
    ask_branch = still and not c.capa_required
    if ask_branch:
        c.capa_required = True
        fields.append("capa_required")
    c.save(update_fields=fields)
    word = "قائمة" if still else "مش قائمة"
    log(c, user, f"متابعة سلامة الغذاء: {action} — المشكلة {word}")
    alerts.send("safety_saved", c, by=user, الاسم=_name(user), الإجراء=action, الحالة=word)
    ready_for_feedback(c, user)
    if ask_branch:
        alerts.send("safety_open", c, by=user, الاسم=_name(user))
    messages.success(request, "اتحفظت متابعة سلامة الغذاء.")
