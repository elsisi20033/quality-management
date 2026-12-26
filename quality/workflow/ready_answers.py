"""«اختار إجابة اتقبلت قبل كده»: whole answers for the corrective action of an item (the cause, what was done now and what
stops it coming back), from the actions accepted before for the same item in any branch. One tap writes the three
(capa-answers.js); the single texts, one per box, are `suggestions` in capa_items.py."""
from .capa_items import SUGGEST_FIELDS


def _norm(text):
    return " ".join((text or "").split())


def ready_answers(e, item_ids, limit):
    """{item id: [{"cause", "immediate", "preventive", "type": its cause type's id, "times": how many times it was accepted}]},
    at most `limit` for each item: the most accepted first, then the newest. Never a draft, nor anything of this visit."""
    from ..models import CorrectiveAction
    if not item_ids or not limit:
        return {}
    accepted = (CorrectiveAction.objects.filter(line__item_id__in=item_ids, review="accepted",
                                                evaluation__deleted_at__isnull=True).exclude(evaluation=e)
                .exclude(cause="").exclude(immediate="").exclude(preventive="")
                .order_by("evaluation__date", "pk").values_list("line__item_id", "cause_type_id", *SUGGEST_FIELDS))
    found = {}   # (item id, the three texts in small letters) -> the answer, as it was last written
    for age, (item_id, type_id, *texts) in enumerate(accepted):
        texts = [_norm(t) for t in texts]
        key = (item_id, *(t.casefold() for t in texts))
        times = found[key]["times"] + 1 if key in found else 1
        found[key] = {**dict(zip(SUGGEST_FIELDS, texts, strict=True)), "type": type_id, "times": times, "age": age}
    out = {}
    for (item_id, *_), answer in sorted(found.items(), key=lambda f: (f[1]["times"], f[1]["age"]), reverse=True):
        answers = out.setdefault(item_id, [])
        if len(answers) < limit:
            answers.append(answer)
    return out


def still_new(answers, tried):
    """Those of `answers` whose preventive action isn't one of the actions in `tried`: a problem that came back needs a
    different one, so the old one isn't offered."""
    used = {_norm(a.preventive).casefold() for a in tried}
    return [w for w in answers if w["preventive"].casefold() not in used]
