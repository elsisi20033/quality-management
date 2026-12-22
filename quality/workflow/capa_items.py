"""The corrective-action items of a report: its problems, the answers suggested from before, objections to a rating
(«اعتراض على التقييم») and their review."""
from django.utils import timezone

from .deadlines import policy
from .telling import _log, alert, name, notify, url


def problem_lines(evaluation):
    """Lines rated with an option marked «problem» (e.g. 0 or 1 of 2): each needs a corrective action from the
    branch. An item another department answers for goes to that department instead (quality/owned/), unless that's
    switched off in «إعدادات الاعتماد». A fault reported before the visit is followed on its claim (quality/claims/)."""
    pol = policy(evaluation.kind)
    to_dept = pol.enabled and pol.owned_route
    return [l for l in evaluation.lines.all() if l.problem and not l.claimed_at
            and not (to_dept and l.department_id)]


def _set(e, **fields):
    for k, v in fields.items():
        setattr(e, k, v)
    e.save(update_fields=list(fields))


def summary(e):
    """«الفرع، النسبة، التقدير، عدد الأخطاء، البنود الحاصلة على 0»."""
    pct = e.totals()[2]
    from ..general import GRADE_WORDS, grade as grade_of
    grade = GRADE_WORDS[grade_of(pct)]
    lines = problem_lines(e)
    zeros = [l.item.label if l.item else l.item_name for l in lines if l.rating == 0]
    text = f"{name(e)}: {pct}% ({grade}) · {len(lines)} خطأ"
    if zeros:
        text += " · صفر: " + "، ".join(zeros[:5]) + (f" و{len(zeros) - 5} غيرهم" if len(zeros) > 5 else "")
    return text


def previous_problem(e, item_id):
    """Whether the item was a problem in this branch's quality visit before this one (None if not rated there)."""
    from ..models import EvaluationLine
    line = (EvaluationLine.objects.filter(evaluation__branch_id=e.branch_id, evaluation__kind=e.kind,
                                          evaluation__deleted_at__isnull=True, evaluation__date__lt=e.date,
                                          item_id=item_id)
            .order_by("-evaluation__date").first())
    return line.problem if line else None


def previous_action(e, item_id):
    """This item's corrective action from an earlier visit of the same branch (to require a different one)."""
    from ..models import CorrectiveAction
    return (CorrectiveAction.objects.filter(evaluation__branch_id=e.branch_id, evaluation__deleted_at__isnull=True,
                                            evaluation__date__lt=e.date, line__item_id=item_id)
            .exclude(preventive="").order_by("-evaluation__date").first())


SUGGEST_FIELDS = ("cause", "immediate", "preventive")


def suggestions(e, item_ids, limit=6):
    """Ready answers for the corrective action form: what was written before for the same item (any branch),
    accepted ones first, then the most used; never a rejected one. {item id: {field: [text, ...]}}."""
    from ..models import CorrectiveAction
    if not item_ids:
        return {}
    rows = (CorrectiveAction.objects.filter(line__item_id__in=item_ids, evaluation__deleted_at__isnull=True)
            .exclude(evaluation=e).exclude(review="rejected")
            .values_list("line__item_id", "review", *SUGGEST_FIELDS))
    score = {}   # (item, field, normalised text) -> [points, text as written]
    for item_id, review, *texts in rows:
        for field, text in zip(SUGGEST_FIELDS, texts, strict=True):
            text = " ".join((text or "").split())
            if len(text) < 3:
                continue
            key = (item_id, field, text.casefold())
            got = score.setdefault(key, [0, text[:300]])
            got[0] += 3 if review == "accepted" else 1
    out = {}
    for (item_id, field, _), (_points, text) in sorted(score.items(), key=lambda kv: -kv[1][0]):
        lst = out.setdefault(item_id, {f: [] for f in SUGGEST_FIELDS})[field]
        if len(lst) < limit:
            lst.append(text)
    return out


def recurring_lines(e):
    """Problems that were problems in the branch's previous visit too (the action didn't work)."""
    out = []
    for l in problem_lines(e):
        if l.item_id and previous_problem(e, l.item_id):
            out.append(l)
    return out


def sync_actions(e):
    """One corrective action per problem line: add the missing ones, drop those whose item is no longer a problem."""
    from ..deleted import for_good
    from ..models import CorrectiveAction
    problems = problem_lines(e)
    have = {a.line_id: a for a in e.actions.all()}
    for l in problems:
        if l.pk not in have:
            CorrectiveAction.objects.create(evaluation=e, line=l)
    for line_id, a in have.items():
        # an accepted dispute stays on record even though its item is no longer a problem
        if line_id not in {l.pk for l in problems} and a.dispute != "accepted":
            if a.updated_at or a.dispute_at:   # someone filled it in: a copy goes to «المحذوفات»
                a.delete()
            else:              # an empty one the app made by itself: nothing to keep
                with for_good():
                    a.delete()


# ---------- disputes («اعتراض على التقييم») ----------

def line_scale(line):
    """The rating scale of a visit line (its item's, or the report's default)."""
    from ..models import Scales
    scales = Scales()
    return scales.for_item(line.item) if line.item_id and line.item else scales.default(line.evaluation.kind)


def dispute_choices(line):
    """The options the branch manager may propose: the scale's options other than the current rating."""
    return [o for o in line_scale(line).choices if o["value"] != line.rating]


def _dispute_detail(a, state, text):
    return {"kind": "dispute", "section": a.line.section, "item": a.line.item_name, "new": state, "old": text}


def settle_disputes(e, user, decisions):
    """The reviewer's answer to the open disputes. `decisions`: {action id: (accepted, new rating, reply)}.
    An accepted dispute changes the item's rating (and its problem flag) for good. Returns {action id: reason}
    for the items that still need a corrective action (rejected, or the new rating is still a problem)."""
    if not decisions:
        return {}
    before = e.totals()[2]
    now = timezone.now()
    details, back, told = [], {}, []
    for a in e.actions.select_related("line", "line__item", "line__evaluation").filter(pk__in=decisions,
                                                                                      dispute="open"):
        ok, rating, reply = decisions[a.pk]
        line = a.line
        if ok:
            scale = line_scale(line)
            a.dispute, a.dispute_old = "accepted", line.rating
            old_label = line.label or line.rating
            if rating != line.rating:
                details.append({"kind": "rating", "section": line.section, "item": line.item_name,
                                "old": line.rating, "new": rating})
            line.rating, line.label, line.problem = rating, scale.label(rating) or line.label, scale.is_problem(rating)
            line.save(update_fields=["rating", "label", "problem"])
            details.append(_dispute_detail(a, "accepted", a.dispute_reason))
            told.append(f"«{line.item_name[:40]}» اتقبل: {old_label} ← {line.label or rating}")
            if line.problem and not a.superseded:
                back[a.pk] = (f"اعتراضك اتقبل والتقييم بقى «{line.label or rating}»، بس البند لسه خطأ: "
                              "اكتب الإجراء التصحيحي.")
        else:
            a.dispute, a.dispute_reply = "rejected", reply
            details.append(_dispute_detail(a, "rejected", reply))
            told.append(f"«{line.item_name[:40]}» اترفض")
            if not a.superseded:   # a newer visit already settled the item: no action asked for it
                back[a.pk] = f"اعتراضك على التقييم اترفض: {reply} — اكتب الإجراء التصحيحي."
        a.dispute_decided_by, a.dispute_decided_at = user, now
        a.save(update_fields=["dispute", "dispute_old", "dispute_reply", "dispute_decided_by", "dispute_decided_at"])
    if details:
        _log(e, user, "disputes_settled", extra=details, old_percent=before)
    if told:
        # the supervisor's own ratings were questioned: tell them how it ended, and the score if it changed
        after = e.totals()[2]
        score = f" — النسبة {before}% ← {after}%" if after != before else ""
        notify([e.created_by], alert("dispute_answer", الزيارة=name(e), الرد=" | ".join(told), النسبة=score),
               url(e), skip=user)
    return back


def counter_disputes(e, user, reasons):
    """«يرفض الاعتراض»: someone with the report's «يرفض الاعتراض» box (e.g. the operations manager) says the items
    were rated right. `reasons`: {action id: why}. The objections are rejected for good and those items go back to
    the branch manager for their corrective action; the other items stay where they are. Returns how many."""
    now = timezone.now()
    done = []
    for a in e.actions.select_related("line").filter(pk__in=reasons, dispute="open"):
        a.dispute, a.dispute_reply = "rejected", reasons[a.pk]
        a.dispute_decided_by, a.dispute_decided_at, a.countered_by = user, now, user
        a.save(update_fields=["dispute", "dispute_reply", "dispute_decided_by", "dispute_decided_at", "countered_by"])
        done.append(a)
    if not done:
        return 0
    _log(e, user, "disputes_countered", extra=[_dispute_detail(a, "rejected", a.dispute_reply) for a in done])
    items = " | ".join(f"«{a.line.item_name[:40]}»: {a.dispute_reply}" for a in done)
    notify([e.created_by], alert("dispute_countered", الزيارة=name(e), البنود=items), url(e), skip=user)
    back = {a.pk: f"التشغيل رفض اعتراضك على التقييم (البند سليم): {a.dispute_reply} — اكتب الإجراء التصحيحي."
            for a in done if not a.settled}
    if back:
        reject_capa(e, user, back, count=False, by="التشغيل", keep=True)
    elif not e.actions.filter(dispute="open").exists() and e.status == "capa_review" and \
            all(a.superseded or a.unanswered or a.review == "accepted" for a in e.actions.all()):
        accept_capa(e, user)   # nothing left to review
    return len(done)


def review_capa(e, user, decisions, bad):
    """The reviewer's whole answer: settle the disputes, then close the visit, or send back the rejected
    actions (`bad`: {action id: reason}) and the items whose dispute didn't take them out of the problems."""
    pol = policy(e.kind)
    back = settle_disputes(e, user, decisions)
    if not back and not bad:   # nothing left to fix: «reject» with only accepted disputes closes it too
        accept_capa(e, user, pol=pol)
        return "closed"
    reject_capa(e, user, {**back, **bad}, pol=pol, count=bool(bad))
    return "returned"


# imported last: these parts use each other, so each loads completely before the other one
from .steps import accept_capa, reject_capa  # noqa: E402
