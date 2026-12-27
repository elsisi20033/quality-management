"""What happens to a complaint after it was sent, besides the feedback call:

- who pays the compensation: charging.py;
- سلامة الغذاء: every quality supervisor («complaint_safety.edit») hears of it; one takes it, picks what they did and
  says whether the problem is still there. Still there = the branch writes a corrective action.

Every change is a line in the complaint's log (ComplaintEvent) and sends its alert (alerts.py: who gets it is set
in «التنبيهات»)."""
from django.contrib import messages
from django.utils import timezone

from ..models import ComplaintEvent
from ..permissions import can
from .common import options
from . import alerts


def log(c, user, text):
    ComplaintEvent.objects.create(complaint=c, user=user, text=text[:300])


def _name(user):
    return user.get_full_name() or user.username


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
