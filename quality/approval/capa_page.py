"""The corrective action page: the branch manager writes it (or objects to a rating), operations and the reviewer
accept it or send items back."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from .. import causes, workflow
from ..general import current as general
from ..models import Evaluation
from ..offline_visits import capa_info
from .capa_item import add_photos, apply_fields, drop_photos, missing_of, need_labels, shared_values, state_of, touch
from .capa_phone import for_the_phone
from .decide import _visit


@for_the_phone
def capa(request, pk):
    """The corrective action of one visit: the branch manager writes it; the quality manager reviews it."""
    e = _visit(request, pk)
    if e.status in ("", "pending", "returned"):
        messages.info(request, "الإجراء التصحيحي بيتكتب بعد ما الزيارة تتعمد.")
        return redirect("detail", pk=pk)
    writer = e.status in ("capa", "capa_returned") and workflow.may_write_capa(request.user, e)
    reviewer = e.status == "capa_review" and workflow.may_review_capa(request.user, e)
    ops = e.status == "capa_ops" and workflow.may_ops_review(request.user, e)
    disputer = writer and workflow.may_dispute(request.user, e)
    # «يرفض الاعتراض» (e.g. the operations manager); the reviewer already answers each objection
    counter = not reviewer and workflow.may_counter(request.user, e)
    actions = list(e.actions.select_related("line", "line__item", "line__evaluation", "cause_type__department",
                                            "picked_dept", "dept", "dept_by")
                   .prefetch_related("photos", "line__photos"))
    if request.method == "POST":
        what = request.POST.get("action")
        if what in ("save", "submit"):
            if not writer:
                raise PermissionDenied
            request.user.on_behalf_of = workflow.on_behalf(request.user, e, "capa")
            return _save_actions(request, e, actions, submit=what == "submit", disputer=disputer)
        if what == "counter":
            if not counter:
                raise PermissionDenied
            return _counter(request, e, actions)
        if what in ("accept", "reject") and ops:
            request.user.on_behalf_of = workflow.on_behalf(request.user, e, "ops")
            return _ops_review(request, e, actions, what)
        if what in ("accept", "reject"):
            if not reviewer:
                raise PermissionDenied
            request.user.on_behalf_of = workflow.on_behalf(request.user, e, "approve")
            return _review(request, e, actions, what)
        return redirect("capa", pk=pk)
    rows = []
    pol = workflow.policy(e.kind)
    easy = writer and general().easy_answers   # «الإجراء بصورة ودوسة»: whole answers, instead of one text at a time
    written_before = workflow.ready_answers if easy else workflow.suggestions
    ready = (written_before(e, {a.line.item_id for a in actions if a.line.item_id},
                            limit=general().capa_suggestions) if writer else {})
    for a in actions:
        prev = workflow.previous_action(e, a.line.item_id) if a.line.item_id else None
        recurring = bool(a.line.item_id and workflow.previous_problem(e, a.line.item_id))
        failed = workflow.failed_actions(e, a, pol) if not a.settled else []
        locked = a.dispute == "open" and not disputer
        # an answer that may not be written again (missing_of refuses it) isn't offered
        tried = failed or ([prev] if prev else [])
        answers = workflow.still_new(ready.get(a.line.item_id, []), tried) if easy else []
        tips = ready.get(a.line.item_id) or {} if not easy else {}
        if tips and recurring and prev:
            # a recurring problem needs a different preventive action than last time: don't offer that one again
            last = " ".join(prev.preventive.split()).casefold()
            tips = {**tips, "preventive": [t for t in tips["preventive"] if t.casefold() != last]}
        if tips and failed:
            tried = {" ".join(p.preventive.split()).casefold() for p in failed}
            tips = {**tips, "preventive": [t for t in tips["preventive"] if t.casefold() not in tried]}
        rows.append({"a": a, "line": a.line, "prev": prev, "recurring": recurring, "failed": failed,
                     "tips": {f: tips.get(f, []) for f in workflow.SUGGEST_FIELDS},
                     "missing": missing_of(e, a, pol.asks_photo(a), pol),
                     "photo_can_wait": writer and pol.capa_photo and not pol.asks_photo(a),
                     "to_dept": causes.goes_to(a, pol) if writer else a.dept,
                     # a dispute can be filed once per item; the reviewer picks the new rating from all options
                     "can_dispute": disputer and a.dispute in ("", "open"),
                     # an objection someone else filed: this writer can't object, so they can't change it either
                     "locked": locked,
                     "easy": easy and not a.settled and not locked, "answers": answers,
                     "write_open": _write_open(a, answers),
                     "choices": workflow.dispute_choices(a.line) if (disputer or reviewer) else [],
                     "all_choices": workflow.line_scale(a.line).choices if a.dispute else [],
                     })
    for n, r in enumerate(rows, 1):
        r["n"], r["state"] = n, state_of(r["a"], r["missing"])
        # sent back by the reviewer: its reason shows in the list too (not just inside the item)
        r["rejected"] = e.status == "capa_returned" and r["a"].review == "rejected" and not r["a"].settled
        r["sent"] = bool(r["a"].sent_at) and not r["missing"] and writer
        r["old_label"] = next((o["label"] for o in r["all_choices"] if o["value"] == r["a"].dispute_old), "")
        r["proposed_label"] = next((o["label"] for o in r["all_choices"] if o["value"] == r["a"].dispute_rating), "")
    return render(request, "quality/capa.html", {
        "e": e, "rows": rows, "writer": writer, "reviewer": reviewer, "ops": ops, "disputer": disputer,
        "counter": counter,
        "open_disputes": sum(1 for a in actions if a.dispute == "open"), "max_photos": general().photos_action,
        "time_left": workflow.time_left_label(e.deadline) if e.deadline else "",
        "closes_at": workflow.close_due(e, pol) if e.status in ("capa", "capa_returned") else None,
        # the after-fix photo of an item sent before its fix date can be added at any time
        "late_photo": not writer and any(a.photo_owed for a in actions) and workflow.may_write_capa(request.user, e),
        "pol": pol, "today": timezone.localdate(),
        "depts": causes.choice_departments(pol) if writer else [],
        "cause_types": causes.active_types() if writer and causes.types_on(pol) else [],
        **_writer_extras(request, e, rows, actions, pol, writer),
    })


def _write_open(a, answers):
    """«الإجراء بصورة ودوسة»: whether the boxes start open: nothing to pick from, an answer that was sent back, or one
    half written."""
    texts = [getattr(a, f) for f in workflow.SUGGEST_FIELDS]
    return not answers or a.review == "rejected" or (any(texts) and not all(texts))


def _writer_extras(request, e, rows, actions, pol, writer):
    """What the «بند بند» page shows the writer: the count of items per state, the shared owner and date, and
    (after «إرسال» with something missing) the list of what is left."""
    if not writer:
        return {}
    counts = {k: sum(1 for r in rows if r["state"] == k) for k in ("done", "part", "todo", "disp", "closed")}
    total = len(rows) - counts["closed"]
    owner, due = shared_values(actions) if pol.capa_shared else ("", None)
    left = [r for r in rows if r["missing"]]
    to_send = sum(1 for r in rows if r["state"] in ("done", "disp") and not r["sent"])
    # «الفتح من غير نت»: what is written waits on the phone while there is no connection (capa-offline.js)
    kept_on_phone = {"capa_info": capa_info(e), "needs": need_labels()} if general().offline_capa else {}
    return {**kept_on_phone, "steps": pol.capa_steps, "to_send": to_send, "counts": counts, "total": total, "ready": counts["done"] + counts["disp"],
            "pct_done": round(100 * counts["done"] / total) if total else 0,
            "pct_part": round(100 * counts["part"] / total) if total else 0,
            "shared_owner": owner, "shared_due": due, "left": left,
            "show_left": bool(left) and request.GET.get("left") == "1"}


def _save_actions(request, e, actions, submit, disputer=False):
    """«حفظ» / «إرسال» of the whole form (every item's answers and photos at once)."""
    errors = []
    pol = workflow.policy(e.kind)
    with transaction.atomic():
        now = Evaluation.objects.select_for_update().get(pk=e.pk)   # sent or reviewed by someone else meanwhile?
        if now.status not in ("capa", "capa_returned"):
            messages.info(request, f"الزيارة حالتها دلوقتي «{now.status_label}».")
            return redirect("detail", pk=e.pk)
        for a in e.actions.select_related("line").filter(pk__in=[a.pk for a in actions]):
            if a.settled:   # its time ran out, or a newer visit settled it: nothing is written in it any more
                continue
            apply_fields(request.POST, a, request.user, disputer, pol)
            changed = drop_photos(request.POST, a, disputer)
            changed = bool(add_photos(a, request.FILES.getlist(f"aphoto_{a.pk}"), errors)) or changed
            if disputer and a.dispute in ("", "open"):
                changed = bool(add_photos(a, request.FILES.getlist(f"dphoto_{a.pk}"), errors, True)) or changed
            if changed:
                touch(a, request.user)
    for msg in errors:
        messages.error(request, msg)
    if not submit:
        messages.success(request, "اتحفظ. لما تخلّص كل الأخطاء دوس «إرسال لمدير الجودة».")
        return redirect("capa", pk=e.pk)
    ready, left = workflow.split(e, pol)   # read again: the photos (and disputes) just saved count
    if left and pol.send_ready and ready:
        new = workflow.send_ready(e, request.user, ready, pol)
        done = f"اتبعت {new} بند. " if new else ""
        messages.success(request, f"{done}لسه فاضل {len(left)} بند، وهيروحوا كلهم للمراجعة لما تكمّلهم.")
        return redirect(reverse("capa", args=[e.pk]) + "?left=1")
    if left:
        # one message, and the page lists what is left in each item (not a red box per item)
        messages.error(request, f"لسه فاضل {len(left)} بند. اللي كتبته اتحفظ، كمّل الناقص وابعت.")
        return redirect(reverse("capa", args=[e.pk]) + "?left=1")
    with transaction.atomic():
        e = Evaluation.objects.select_for_update(of=("self",)).select_related("branch").get(pk=e.pk)
        if e.status not in ("capa", "capa_returned"):
            messages.info(request, f"الزيارة حالتها دلوقتي «{e.status_label}».")
            return redirect("detail", pk=e.pk)
        workflow.submit_capa(e, request.user)
    messages.success(request, "اتبعت الإجراء التصحيحي للتشغيل يعتمده." if e.status == "capa_ops"
                     else "اتبعت الإجراء التصحيحي والاعتراضات لمدير الجودة." if e.status == "capa_review"
                     else "اتبعت الإجراء التصحيحي، والزيارة اتقفلت.")
    return redirect("detail", pk=e.pk)


def _review(request, e, actions, what):
    decisions, errors = {}, []
    for a in actions:
        if a.dispute != "open":
            continue
        answer = request.POST.get(f"dispute_ok_{a.pk}")
        if answer == "1":
            raw = request.POST.get(f"dispute_new_{a.pk}", "")
            valid = {o["value"] for o in workflow.line_scale(a.line).choices}
            if not raw.isdigit() or int(raw) not in valid:
                errors.append(f"«{a.line.item_name[:50]}»: اختار التقييم الجديد.")
                continue
            decisions[a.pk] = (True, int(raw), "")
        elif answer == "0":
            reply = request.POST.get(f"dispute_reply_{a.pk}", "").strip()[:2000]
            if not reply:
                errors.append(f"«{a.line.item_name[:50]}»: اكتب سبب رفض الاعتراض.")
                continue
            decisions[a.pk] = (False, None, reply)
        else:
            errors.append(f"«{a.line.item_name[:50]}»: رد على الاعتراض (قبول أو رفض).")
    bad = {}
    if what == "reject":
        for a in actions:
            if a.dispute != "open" and not a.settled and request.POST.get(f"bad_{a.pk}"):
                bad[a.pk] = request.POST.get(f"why_{a.pk}", "").strip()
        if not bad and not decisions:
            errors.append("علّم البنود اللي الإجراء بتاعها مش مقبول.")
        elif not all(bad.values()):
            errors.append("اكتب سبب الرفض لكل بند مرفوض، زي «الإجراء الوقائي غير واضح».")
    if errors:
        for msg in errors[:8]:
            messages.error(request, msg)
        return redirect("capa", pk=e.pk)
    with transaction.atomic():
        e = Evaluation.objects.select_for_update(of=("self",)).select_related("branch").get(pk=e.pk)
        if e.status != "capa_review":
            messages.info(request, f"الزيارة حالتها دلوقتي «{e.status_label}».")
            return redirect("detail", pk=e.pk)
        result = workflow.review_capa(e, request.user, decisions, bad)
    if result == "closed":
        messages.success(request, "اتقبل الإجراء التصحيحي، والزيارة اتقفلت."
                         + (" والدرجة اتعدّلت حسب الاعتراضات المقبولة." if decisions else ""))
    else:
        messages.success(request, "رجع لمدير الفرع يكمّل الإجراء التصحيحي." if not bad
                         else "الإجراء رجع لمدير الفرع للتعديل.")
    return redirect("detail", pk=e.pk)


def _ops_review(request, e, actions, what):
    """Operations approve the corrective action on to the approver, or send marked items back with a reason."""
    bad = {}
    if what == "reject":
        for a in actions:
            if a.dispute != "open" and not a.settled and request.POST.get(f"bad_{a.pk}"):
                bad[a.pk] = request.POST.get(f"why_{a.pk}", "").strip()
        error = ("علّم البنود اللي الإجراء بتاعها مش مقبول." if not bad else
                 "اكتب سبب الرفض لكل بند مرفوض، زي «الإجراء الوقائي غير واضح»." if not all(bad.values()) else "")
        if error:
            messages.error(request, error)
            return redirect("capa", pk=e.pk)
    with transaction.atomic():
        e = Evaluation.objects.select_for_update(of=("self",)).select_related("branch").get(pk=e.pk)
        if e.status != "capa_ops":
            messages.info(request, f"الزيارة حالتها دلوقتي «{e.status_label}».")
            return redirect("detail", pk=e.pk)
        result = workflow.ops_decide(e, request.user, bad)
    messages.success(request, "الإجراء رجع لمدير الفرع للتعديل." if result == "returned" else
                     f"اتعمد الإجراء ووصل لـ{e.approver_title} يراجعه." if result == "capa_review" else
                     "اتعمد الإجراء والزيارة اتقفلت.")
    return redirect("detail", pk=e.pk)


def _counter(request, e, actions):
    """«يرفض الاعتراض»: the marked objections are rejected (the item was rated right), and those items go back to
    the branch manager for their corrective action."""
    reasons, errors = {}, []
    for a in actions:
        if a.dispute == "open" and request.POST.get(f"counter_{a.pk}"):
            reasons[a.pk] = request.POST.get(f"counter_why_{a.pk}", "").strip()[:2000]
            if not reasons[a.pk]:
                errors.append(f"«{a.line.item_name[:50]}»: اكتب ليه البند متقيّم صح.")
    if not reasons:
        errors.append("علّم الاعتراضات اللي بترفضها.")
    if errors:
        for msg in errors[:8]:
            messages.error(request, msg)
        return redirect("capa", pk=e.pk)
    with transaction.atomic():
        e = Evaluation.objects.select_for_update(of=("self",)).select_related("branch").get(pk=e.pk)
        if e.status not in ("capa_ops", "capa_review"):
            messages.info(request, f"الزيارة حالتها دلوقتي «{e.status_label}».")
            return redirect("detail", pk=e.pk)
        n = workflow.counter_disputes(e, request.user, reasons)
    messages.success(request, f"اترفض {n} اعتراض على التقييم، والبنود رجعت لمدير الفرع يكتب الإجراء التصحيحي.")
    return redirect("detail", pk=e.pk)
