"""One item of the corrective action at a time: what is still missing in it, and the small saves the
«بند بند» page makes while the branch manager writes (one item's answers, one photo, the owner and date of all
items). Saving a little at a time keeps the work safe on a weak phone connection: nothing waits for one big
form with every photo in it."""
import datetime

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .. import causes, workflow
from ..general import current as general
from ..images import InvalidImage, shrink
from ..models import ActionPhoto, CauseType, CorrectiveAction, Evaluation
from .capa_phone import for_the_phone
from .decide import _visit

TEXT_FIELDS = ("cause", "immediate", "preventive", "owner", "root_cause")
SAME_AS_LAST = "إجراء وقائي مختلف عن المرة اللي فاتت"
ROOT_CAUSE = "السبب الجذري"
SAME_AS_BEFORE = "إجراء وقائي مختلف عن المرات اللي فاتت"


def _norm(text):
    return " ".join((text or "").split())


PICK_ANSWER = "اختار هترد إزاي"


def save_answer(post, a, disputer):
    """«هترد إزاي على البند ده؟»: a corrective action, another department, or an objection to the rating."""
    choice = post.get(f"answer_{a.pk}")
    if choice is None and post.get(f"dispute_{a.pk}"):   # a page opened before the three answers existed
        choice = "dispute"
    if choice not in ("action", "dept", "dispute"):
        return
    if choice == "dispute" or a.dispute == "open":
        if not disputer or a.dispute not in ("", "open"):
            return
        save_dispute(post, a, choice == "dispute")
    a.answer = choice


def save_dispute(post, a, wanted):
    """Files the objection to the item's rating (or takes it back when another answer was picked)."""
    if wanted:
        a.dispute = "open"
        a.dispute_reason = post.get(f"dispute_reason_{a.pk}", "").strip()[:2000]
        raw = post.get(f"dispute_rating_{a.pk}", "")
        valid = {o["value"] for o in workflow.dispute_choices(a.line)}
        a.dispute_rating = int(raw) if raw.isdigit() and int(raw) in valid else None
    else:
        a.dispute, a.dispute_reason, a.dispute_rating = "", "", None


def _values(a):
    return (a.answer, a.picked_dept_id, a.dept_reason, a.cause_type_id, a.cause, a.immediate, a.preventive, a.owner, a.due, a.dispute, a.dispute_reason,
            a.dispute_rating, a.root_cause)


def _cause_type(post, a):
    """The «نوع السبب» chosen for item `a` (an active type from the list, or none)."""
    raw = post.get(f"cause_type_{a.pk}", "")
    a.cause_type = CauseType.objects.filter(pk=raw, active=True).first() if raw.isdigit() else None


def _picked_dept(post, a, pol):
    """The department chosen for «المشكلة تبع إدارة تانية» (one of those the settings offer, or none)."""
    raw = post.get(f"picked_dept_{a.pk}", "")
    a.picked_dept = next((d for d in causes.choice_departments(pol) if str(d.pk) == raw), None)


def apply_fields(post, a, user, disputer, pol):
    """Puts what was sent for item `a` (fields named like «cause_12») on it and saves it, only when something
    changed: the time of the last change tells whether a rejected item was edited after its rejection."""
    before = _values(a)
    save_answer(post, a, disputer)
    for f in TEXT_FIELDS:
        if f"{f}_{a.pk}" in post:
            setattr(a, f, post.get(f"{f}_{a.pk}", "").strip()[:2000 if f != "owner" else 150])
    if f"due_{a.pk}" in post:
        a.due = _date(post.get(f"due_{a.pk}", ""))
    if f"cause_type_{a.pk}" in post:
        _cause_type(post, a)
    if f"picked_dept_{a.pk}" in post:
        _picked_dept(post, a, pol)
    if f"dept_reason_{a.pk}" in post:
        a.dept_reason = post.get(f"dept_reason_{a.pk}", "").strip()[:2000]
    if _values(a) != before:
        touch(a, user)


def _changed(a, user):
    a.updated_by, a.updated_at = user, timezone.now()
    if a.review == "accepted":   # what was accepted isn't what is written now: the reviewer reads it again
        a.review = ""


def touch(a, user):
    """Marks item `a` as changed now by `user`."""
    _changed(a, user)
    a.save()


def touch_only(a, user):
    """As `touch`, without writing the answers again: a photo takes a while to go up, and the answer picked or typed
    meanwhile was saved by another request."""
    _changed(a, user)
    a.save(update_fields=["updated_by", "updated_at", "review"])


def add_photos(a, uploads, errors, for_dispute=False):
    """Adds the photos sent for item `a` (after the fix, or with the objection), up to the most allowed of each;
    what fails goes in `errors`."""
    most = general().photos_action
    room = most - a.photos.filter(for_dispute=for_dispute).count()
    if len(uploads) > room:
        errors.append(f"«{a.line.item_name[:50]}»: أقصى عدد {most} صور.")
    added = []
    for up in uploads[:max(room, 0)]:
        try:
            content, _ = shrink(up)
        except InvalidImage as exc:
            errors.append(f"«{a.line.item_name[:50]}» — {up.name}: {exc}")
            continue
        added.append(ActionPhoto.objects.create(action=a, image=content, size_bytes=content.size,
                                               for_dispute=for_dispute))
    if added and not for_dispute and a.photo_owed:
        a.photo_owed = False
        a.save(update_fields=["photo_owed"])
    return added


def drop_photos(post, a, disputer):
    """Takes away the photos marked «شيل» on item `a`; says whether there were any. The photos of an objection stay
    unless this person may object and it hasn't been answered yet."""
    drop = {int(x) for x in post.getlist(f"del_aphoto_{a.pk}") + post.getlist(f"del_dphoto_{a.pk}") if x.isdigit()}
    photos = a.photos.filter(pk__in=drop)
    if not (disputer and a.dispute in ("", "open")):
        photos = photos.filter(for_dispute=False)
    return bool(drop and photos.delete()[0])


def _date(raw):
    try:
        return datetime.date.fromisoformat(raw)
    except ValueError:
        return None


FIX_REJECTED = "تعديل حسب سبب الرفض"
DISPUTE_REASON = "سبب الاعتراض"


def need_labels():
    """What is said to be missing while a box of the page is empty, in the words of `missing_of`. The page carries them, so
    the phone can say it with no connection too (capa-offline.js)."""
    own_names = {f: CorrectiveAction._meta.get_field(f).verbose_name for f in CorrectiveAction.FIELDS}
    return {**own_names, **CorrectiveAction.LACKS, "root_cause": ROOT_CAUSE, "dispute_reason": DISPUTE_REASON,
            "answer": PICK_ANSWER}


def rejected_unchanged(e, a):
    """The reviewer sent item `a` back and nothing in it changed since (its answers or its photos)."""
    if e.status != "capa_returned" or a.review != "rejected":
        return False
    return not (a.updated_at and e.stage_at and a.updated_at > e.stage_at)


def missing_of(e, a, need_photo, pol=None):
    """What item `a` still needs before the action can be sent (the labels shown to the branch manager). The cause
    type is asked for when its list is on; an item whose cause goes to a department needs no preventive action."""
    if a.settled:
        return []
    if a.dispute == "open":
        return [] if a.dispute_reason else [DISPUTE_REASON]
    pol = pol or workflow.policy(e.kind)
    mode = a.mode
    if mode == "" or (mode == "dept" and not causes.choice_departments(pol)):   # not picked, or no longer offered
        return [PICK_ANSWER]
    need_type, to_dept = causes.types_on(pol), causes.goes_to(a, pol) is not None
    out = ([FIX_REJECTED] if rejected_unchanged(e, a) else []) + a.missing(need_photo, need_type, to_dept)
    if mode == "action" and not to_dept:   # a problem that keeps coming back asks for more (workflow/repeats.py)
        failed = workflow.failed_actions(e, a, pol)
        if failed:
            if not a.root_cause:
                out.append(ROOT_CAUSE)
            if a.preventive and _norm(a.preventive) in {_norm(p.preventive) for p in failed}:
                out.append(SAME_AS_BEFORE)
            return out
    prev = (workflow.previous_action(e, a.line.item_id) if a.line.item_id and a.preventive and mode == "action" and not to_dept
            else None)
    if prev and _norm(prev.preventive) == _norm(a.preventive):
        out.append(SAME_AS_LAST)
    return out


def state_of(a, missing):
    """One word for the item's place in the list: closed / disputed / done / partly written / not started."""
    if a.settled:
        return "closed"
    if a.dispute == "open":
        return "disp" if not missing else "part"
    if not missing:
        return "done"
    return "part" if a.mode else "todo"


def _writer_visit(request, pk):
    """The visit, when this person may write its corrective action now (else PermissionDenied). Its row is locked
    till the save ends, so it can't be sent or reviewed in the middle."""
    e = _visit(request, pk)
    e.status = Evaluation.objects.select_for_update().get(pk=e.pk).status
    if e.status not in ("capa", "capa_returned") or not workflow.may_write_capa(request.user, e):
        raise PermissionDenied
    request.user.on_behalf_of = workflow.on_behalf(request.user, e, "capa")
    return e


def _item_json(e, a):
    pol = workflow.policy(e.kind)
    missing = missing_of(e, a, pol.asks_photo(a), pol)
    return {"id": a.pk, "state": state_of(a, missing), "missing": missing, "sent": bool(a.sent_at and not missing)}


@require_POST
@for_the_phone
@transaction.atomic
def capa_item_save(request, pk, aid):
    """Saves the answers of one item (and takes away the photos marked «شيل»), and says what it still needs."""
    e = _writer_visit(request, pk)
    a = get_object_or_404(e.actions.select_related("line"), pk=aid, superseded="", unanswered=False)
    disputer = workflow.may_dispute(request.user, e)
    apply_fields(request.POST, a, request.user, disputer, workflow.policy(e.kind))
    if drop_photos(request.POST, a, disputer):
        touch(a, request.user)
    return JsonResponse(_item_json(e, a))


@require_POST
@for_the_phone
@transaction.atomic
def capa_photo_add(request, pk, aid):
    """Uploads one photo of one item (after the fix, or `kind=dispute` with the objection), right when it is taken.
    `uid`: the phone's own name for it. When the phone didn't hear the answer it sends the photo again: it is kept once."""
    e = _writer_visit(request, pk)
    a = get_object_or_404(e.actions.select_related("line"), pk=aid, superseded="", unanswered=False)
    for_dispute = request.POST.get("kind") == "dispute"
    if for_dispute and not (workflow.may_dispute(request.user, e) and a.dispute in ("", "open")):
        raise PermissionDenied
    uid = request.POST.get("uid", "")[:32]
    photo = a.photos.filter(uid=uid).first() if uid else None
    if photo is None:
        errors = []
        added = add_photos(a, request.FILES.getlist("photo")[:1], errors, for_dispute)
        if not added:
            return JsonResponse({"errors": errors or ["مفيش صورة."]}, status=422)
        photo = added[0]
        photo.uid = uid
        photo.save(update_fields=["uid"])
        touch_only(a, request.user)
    return JsonResponse({**_item_json(e, a), "photo": {"id": photo.pk, "url": photo.image.url}})


def shared_values(actions):
    """The owner and date most items have (shown in the «لكل البنود» box)."""
    open_ones = [a for a in actions if not a.settled and a.dispute != "open"]

    def most(values):
        values = [v for v in values if v]
        return max(set(values), key=values.count) if values else None
    return most(a.owner for a in open_ones) or "", most(a.due for a in open_ones)


@require_POST
@transaction.atomic
def capa_shared(request, pk):
    """«لكل البنود»: one owner and date for every item that had none, or had the old shared one (an item changed
    on its own keeps its own)."""
    e = _writer_visit(request, pk)
    if not workflow.policy(e.kind).capa_shared:
        raise PermissionDenied
    owner = request.POST.get("owner", "").strip()[:150]
    due = _date(request.POST.get("due", ""))
    actions = list(e.actions.select_related("line").filter(superseded="", unanswered=False))
    # the values the box showed before (sent by the page); an item with another value was changed on its own
    old_owner, old_due = shared_values(actions)
    old_owner = request.POST.get("old_owner", old_owner).strip()
    old_due = _date(request.POST["old_due"]) if "old_due" in request.POST else old_due
    for a in actions:
        if a.dispute == "open":
            continue
        before = (a.owner, a.due)
        if owner and a.owner in ("", old_owner):
            a.owner = owner
        if due and a.due in (None, old_due):
            a.due = due
        if (a.owner, a.due) != before:
            touch(a, request.user)
    return JsonResponse({"items": [_item_json(e, a) for a in actions]})


@require_POST
def capa_late_photo(request, pk, aid):
    """The after-fix photo of an item that was sent before its fix date (workflow/ready_items.py): added by whoever
    writes the action, also after the visit closed."""
    e = _visit(request, pk)
    if not workflow.may_write_capa(request.user, e):
        raise PermissionDenied
    a = get_object_or_404(e.actions.select_related("line"), pk=aid, photo_owed=True)
    errors = []
    added = add_photos(a, request.FILES.getlist(f"late_{a.pk}"), errors)
    for msg in errors or ([] if added else ["اختار الصورة الأول."]):
        messages.error(request, msg)
    if added:
        messages.success(request, "الصورة اتضافت، والبند كده كامل.")
    return redirect(reverse("capa", args=[e.pk]) + f"#item-{a.pk}")
