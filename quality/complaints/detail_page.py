"""One complaint (no review step for now: the review saved on older complaints is still shown): the feedback call, the branch's corrective action, who pays the
compensation and the food-safety follow-up (followup.py), whose responsibility it is and its root cause
(responsibility.py), «المتابعات» between the departments and the call centre (replies.py, updates.py), who recorded and edited it (only for «complaint_who.view»:
the call centre and delivery), its log, and deleting it."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .. import undo
from ..models import CHARGE_CHOICES, UNVERIFIED_LABEL, Branch, ComplaintType
from ..permissions import allowed_branches, can, require
from . import followup, replies, responsibility, updates
from .answering import asked_of
from .common import locked, may_change, options, scoped
from .message import whatsapp
from .phone import sees_phone
from .telling import charge_askers
from . import alerts

# ── one complaint: feedback, corrective action ───────────────────────────────────────────────────────────────

OPENS = ("complaint.view", "complaint.edit", "complaint_safety.edit")


def _staff_note(c):
    """The note its problem type shows the call centre (e.g. food safety: the product must come back)."""
    return ComplaintType.objects.filter(name=c.type).values_list("staff_note", flat=True).first() or ""


def _may(user, c):
    """What this person may do on the page of complaint `c`: {step: bool}."""
    in_branch = allowed_branches(user).filter(pk=c.branch_id).exists()
    changes = may_change(user, c)
    return {
        "edit": can(user, "complaint.edit") and changes,
        "delete": can(user, "complaint.delete") and changes,
        "feedback": can(user, "complaint_feedback.edit") and changes,   # قسم الفيدباك والمتابعة
        "capa": c.capa_required and can(user, "complaint.capa") and in_branch,
        "charge": can(user, "complaint_charge.edit") and in_branch,
        "safety": followup.may_safety(user, c),
        "cause": can(user, responsibility.CAP) and in_branch,
        "who": can(user, "complaint_who.view"),   # the names of who recorded / edited it (call centre and delivery)
    }


def _do_step(request, c, may):
    """The page's buttons: does the step named by `step` on the locked complaint, and goes back to its page."""
    step = request.POST.get("step")
    P = request.POST
    user, now = request.user, timezone.now()
    if step == "feedback" and may["feedback"]:
        fb = P.get("feedback", "")
        if fb not in options("feedback"):
            messages.error(request, "اختار نتيجة الفيد باك.")
        else:
            replies.keep_old_call(c)
            c.feedback, c.feedback_note = fb, P.get("feedback_note", "").strip()
            c.feedback_by, c.feedback_at = user, now
            c.save(update_fields=["feedback", "feedback_note", "feedback_by", "feedback_at", "updated_at"])
            replies.save_call(c, user, fb, c.feedback_note, now)   # the calls before it stay in «المتابعات»
            messages.success(request, "اتحفظ الفيد باك.")
    elif step == "capa" and may["capa"]:
        cause, action = P.get("capa_cause", "").strip(), P.get("capa_action", "").strip()
        if not cause or not action:
            messages.error(request, "اكتب سبب المشكلة والإجراء التصحيحي.")
        else:
            first = not c.capa_action
            c.capa_cause, c.capa_action, c.capa_by, c.capa_at = cause, action, user, now
            c.save(update_fields=["capa_cause", "capa_action", "capa_by", "capa_at", "updated_at"])
            if first:
                alerts.send("capa_written", c, by=user, الاسم=followup._name(user))
            if first:
                followup.ready_for_feedback(c, user)
            messages.success(request, "اتحفظ الإجراء التصحيحي.")
    elif step == "charge" and may["charge"]:
        followup.save_charge(request, c)
    elif step == "take" and may["safety"]:
        followup.take_safety(request, c)
    elif step == "safety" and may["safety"]:
        followup.save_safety(request, c)
    elif step == "cause" and may["cause"]:
        if responsibility.save(request, c):
            messages.success(request, "اتحفظت المسؤولية والسبب الجذري.")
        else:
            messages.info(request, "مفيش تغيير.")
    elif step == "dept_action":
        responsibility.write_action(request, c)
    elif step == "reply":
        replies.save(request, c)
    else:
        raise PermissionDenied
    return redirect("complaint_detail", pk=c.pk)


def complaint_detail(request, pk):
    user = request.user
    c = scoped(user).prefetch_related("photos", "videos").filter(pk=pk).first()
    # a department asked about it (الإنتاج، المخازن...) opens it without any complaint permission
    if not any(can(user, cap) for cap in OPENS) and not (c and asked_of(user).filter(complaint=c).exists()):
        raise PermissionDenied
    if c is None:
        raise Http404
    if request.method == "POST":
        with transaction.atomic():   # locked first: two people saving at once don't write over each other
            c = locked(c.pk)
            return _do_step(request, c, _may(user, c))
    may = _may(user, c)
    show_phone = sees_phone(user)   # the customer's number, or stars (complaints/phone.py)
    if request.GET.get("new") == "1":   # just saved: send the message, copy it, or record another one
        msg = whatsapp(c, show_phone=show_phone)
        from urllib.parse import quote
        return render(request, "quality/complaints/sent.html", {
            "c": c, "msg": msg, "wa_link": "https://wa.me/?text=" + quote(msg), "told": followup.told_names(c),
            "staff_note": _staff_note(c)})
    history = list(scoped(user).filter(phone=c.phone).exclude(pk=c.pk).select_related("branch")
                   .order_by("-date", "-id")[:10])
    msg = whatsapp(c, history=sum(1 for h in history if (h.date, h.pk) < (c.date, c.pk)), show_phone=show_phone)
    from urllib.parse import quote
    return render(request, "quality/complaints/detail.html", {
        "c": c, "may": may, "show_phone": show_phone, "msg": msg, "wa_link": "https://wa.me/?text=" + quote(msg), "history": history,
        "feedbacks": options("feedback"),
        "charges": CHARGE_CHOICES, "unverified_label": UNVERIFIED_LABEL,
        "safety_actions": options("safety", c.safety_action),
        "events": c.events.select_related("user")[:50],
        "staff_note": _staff_note(c) if may["edit"] else "",
        "updates": updates.timeline(c, may["who"]), "writers": replies.writes_as(user, c),
        "told_sides": replies.told_sides(c),
        "dept_actions": responsibility.actions_for(user, c),
        **(responsibility.form_context(user, c) if may["cause"] else {}),
        **(_charge_choices(c) if may["charge"] else {}),
    })


def _charge_choices(c):
    """The lists of the «تحميل التعويض» form: the branches, and who may be named as the one who asked."""
    groups = charge_askers(c.branch)
    if c.charge_asked_by and c.charge_asked_by not in {n for _, names in groups for n in names}:
        groups.append(("اتسجل قبل كده", [c.charge_asked_by]))   # a name saved earlier stays selectable
    names = set(Branch.objects.filter(active=True, type="sales").values_list("name", flat=True))
    names |= {c.charge_branch} - {""}
    return {"charge_branches": sorted(names), "charge_askers": groups}


@require("complaint.delete")
def complaint_delete(request, pk):
    c = get_object_or_404(scoped(request.user), pk=pk)
    if not may_change(request.user, c):
        raise PermissionDenied
    if request.method != "POST":
        return redirect("complaint_detail", pk=pk)
    label = f"رقم {c.pk} ({c.branch} — {c.date:%Y-%m-%d})"
    with transaction.atomic():
        for photo in c.photos.all():
            photo.delete()
        for video in c.videos.all():
            video.delete()
        c.delete()
    undo.deleted(request, f"اتمسحت الشكوى {label}.")
    return redirect("complaints")
