"""One item of the corrective action at a time: what is still missing in it, and the small saves the
«بند بند» page makes while the branch manager writes (one item's answers, one photo, the owner and date of all
items). Saving a little at a time keeps the work safe on a weak phone connection: nothing waits for one big
form with every photo in it."""
import datetime

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_POST

from .. import causes, workflow
from ..general import current as general
from ..images import InvalidImage, shrink
from ..models import ActionPhoto, CauseType
from .decide import _visit

TEXT_FIELDS = ("cause", "immediate", "preventive", "owner")
SAME_AS_LAST = "إجراء وقائي مختلف عن المرة اللي فاتت"


def _norm(text):
    return " ".join((text or "").split())


def save_dispute(post, a):
    """The «أعترض على التقييم» part of one item (only on forms that show it)."""
    if f"dispute_set_{a.pk}" not in post or a.dispute not in ("", "open"):
        return
    if post.get(f"dispute_{a.pk}"):
        a.dispute = "open"
        a.dispute_reason = post.get(f"dispute_reason_{a.pk}", "").strip()[:2000]
        raw = post.get(f"dispute_rating_{a.pk}", "")
        valid = {o["value"] for o in workflow.dispute_choices(a.line)}
        a.dispute_rating = int(raw) if raw.isdigit() and int(raw) in valid else None
    else:
        a.dispute, a.dispute_reason, a.dispute_rating = "", "", None


def _values(a):
    return (a.cause_type_id, a.cause, a.immediate, a.preventive, a.owner, a.due, a.dispute, a.dispute_reason,
            a.dispute_rating)


def _cause_type(post, a):
    """The «نوع السبب» chosen for item `a` (an active type from the list, or none)."""
    raw = post.get(f"cause_type_{a.pk}", "")
    a.cause_type = CauseType.objects.filter(pk=raw, active=True).first() if raw.isdigit() else None


def apply_fields(post, a, user, disputer):
    """Puts what was sent for item `a` (fields named like «cause_12») on it and saves it, only when something
    changed: the time of the last change tells whether a rejected item was edited after its rejection."""
    before = _values(a)
    if disputer:
        save_dispute(post, a)
    for f in TEXT_FIELDS:
        if f"{f}_{a.pk}" in post:
            setattr(a, f, post.get(f"{f}_{a.pk}", "").strip()[:2000 if f != "owner" else 150])
    if f"due_{a.pk}" in post:
        a.due = _date(post.get(f"due_{a.pk}", ""))
    if f"cause_type_{a.pk}" in post:
        _cause_type(post, a)
    if _values(a) != before:
        touch(a, user)


def touch(a, user):
    """Marks item `a` as changed now by `user`."""
    a.updated_by, a.updated_at = user, timezone.now()
    a.save()


def add_photos(a, uploads, errors):
    """Adds the after-fix photos sent for item `a`, up to the most allowed; what fails goes in `errors`."""
    most = general().photos_action
    room = most - a.photos.count()
    if len(uploads) > room:
        errors.append(f"«{a.line.item_name[:50]}»: أقصى عدد {most} صور.")
    added = []
    for up in uploads[:max(room, 0)]:
        try:
            content, _ = shrink(up)
        except InvalidImage as exc:
            errors.append(f"«{a.line.item_name[:50]}» — {up.name}: {exc}")
            continue
        added.append(ActionPhoto.objects.create(action=a, image=content, size_bytes=content.size))
    return added


def _date(raw):
    try:
        return datetime.date.fromisoformat(raw)
    except ValueError:
        return None


FIX_REJECTED = "تعديل حسب سبب الرفض"


def rejected_unchanged(e, a):
    """The reviewer sent item `a` back and nothing in it changed since (its answers or its photos)."""
    if e.status != "capa_returned" or a.review != "rejected":
        return False
    return not (a.updated_at and e.stage_at and a.updated_at > e.stage_at)


def missing_of(e, a, need_photo, pol=None):
    """What item `a` still needs before the action can be sent (the labels shown to the branch manager). The cause
    type is asked for when its list is on; an item whose cause goes to a department needs no preventive action."""
    if a.superseded:
        return []
    if a.dispute == "open":
        return [] if a.dispute_reason else ["سبب الاعتراض"]
    pol = pol or workflow.policy(e.kind)
    need_type, to_dept = causes.types_on(pol), causes.goes_to(a, pol) is not None
    out = ([FIX_REJECTED] if rejected_unchanged(e, a) else []) + a.missing(need_photo, need_type, to_dept)
    prev = (workflow.previous_action(e, a.line.item_id) if a.line.item_id and a.preventive and not to_dept
            else None)
    if prev and _norm(prev.preventive) == _norm(a.preventive):
        out.append(SAME_AS_LAST)
    return out


def state_of(a, missing):
    """One word for the item's place in the list: closed / disputed / done / partly written / not started."""
    if a.superseded:
        return "closed"
    if a.dispute == "open":
        return "disp" if not missing else "part"
    if not missing:
        return "done"
    started = (any(getattr(a, f) for f in ("cause", "immediate", "preventive")) or a.cause_type_id
               or a.photos.exists())
    return "part" if started else "todo"


def _writer_visit(request, pk):
    """The visit, when this person may write its corrective action now (else PermissionDenied)."""
    e = _visit(request, pk)
    if e.status not in ("capa", "capa_returned") or not workflow.may_write_capa(request.user, e):
        raise PermissionDenied
    request.user.on_behalf_of = workflow.on_behalf(request.user, e, "capa")
    return e


def _item_json(e, a):
    pol = workflow.policy(e.kind)
    missing = missing_of(e, a, pol.capa_photo, pol)
    return {"id": a.pk, "state": state_of(a, missing), "missing": missing}


@require_POST
def capa_item_save(request, pk, aid):
    """Saves the answers of one item (and takes away the photos marked «شيل»), and says what it still needs."""
    e = _writer_visit(request, pk)
    a = get_object_or_404(e.actions.select_related("line"), pk=aid, superseded="")
    apply_fields(request.POST, a, request.user, workflow.may_dispute(request.user, e))
    drop = {int(x) for x in request.POST.getlist(f"del_aphoto_{a.pk}") if x.isdigit()}
    if drop and a.photos.filter(pk__in=drop).delete()[0]:
        touch(a, request.user)
    return JsonResponse(_item_json(e, a))


@require_POST
def capa_photo_add(request, pk, aid):
    """Uploads one after-fix photo of one item, right when it is taken."""
    e = _writer_visit(request, pk)
    a = get_object_or_404(e.actions.select_related("line"), pk=aid, superseded="")
    errors = []
    added = add_photos(a, request.FILES.getlist("photo")[:1], errors)
    if added:
        touch(a, request.user)
    if not added:
        return JsonResponse({"error": errors[0] if errors else "مفيش صورة."}, status=400)
    return JsonResponse({**_item_json(e, a), "photo": {"id": added[0].pk, "url": added[0].image.url}})


def shared_values(actions):
    """The owner and date most items have (shown in the «لكل البنود» box)."""
    open_ones = [a for a in actions if not a.superseded and a.dispute != "open"]

    def most(values):
        values = [v for v in values if v]
        return max(set(values), key=values.count) if values else None
    return most(a.owner for a in open_ones) or "", most(a.due for a in open_ones)


@require_POST
def capa_shared(request, pk):
    """«لكل البنود»: one owner and date for every item that had none, or had the old shared one (an item changed
    on its own keeps its own)."""
    e = _writer_visit(request, pk)
    if not workflow.policy(e.kind).capa_shared:
        raise PermissionDenied
    owner = request.POST.get("owner", "").strip()[:150]
    due = _date(request.POST.get("due", ""))
    actions = list(e.actions.select_related("line").filter(superseded=""))
    # the values the box showed before (sent by the page); an item with another value was changed on its own
    old_owner, old_due = shared_values(actions)
    old_owner = request.POST.get("old_owner", old_owner).strip()
    old_due = _date(request.POST["old_due"]) if "old_due" in request.POST else old_due
    with transaction.atomic():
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
