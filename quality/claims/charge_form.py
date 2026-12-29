"""What the quality team's form shows on a claim's page (claims/_charge.html): the items to choose from, the ones
suggested first, and who the score may count on."""
from ..models import ClaimSettings
from .charge import charge_departments, items_by_report, moves_to
from .common import handler_id
from .suggest import NONE, suggest


def _reports(claim, s):
    """The items in one tab per report. The tab a maintenance claim opens on is the maintenance report's."""
    reports = items_by_report(claim.branch, s)
    first = "maintenance" if claim.is_maintenance else "quality"
    reports.sort(key=lambda found: found[0].key != first)   # the others keep their order
    return [{"type": report, "sections": sections, "count": sum(len(items) for _, items in sections)}
            for report, sections in reports]


def _choice(claim, dept, s):
    """One answer to «يتحمّل على مين؟» (`dept` None: the branch), and the department the claim would move to."""
    if dept:
        chosen = claim.charge == "dept" and claim.charge_dept_id == dept.pk
    else:
        chosen = claim.charge == "branch"
    return {"value": dept.pk if dept else "branch", "name": str(dept) if dept else "الفرع", "chosen": chosen,
            "moves": moves_to(claim, dept, s)}


def charge_form(claim):
    """The usual answers are large (`usual`: the department that has the claim, and the branch); the other departments
    are behind a button (`others`)."""
    s = ClaimSettings.get()
    reports = _reports(claim, s)
    items = [item for report in reports for _, found in report["sections"] for item in found]
    departments = charge_departments()
    now = [d for d in departments if d.pk == handler_id(claim, s)]
    others = [_choice(claim, d, s) for d in departments if d not in now]
    return {
        "reports": reports, "chosen": {i.pk for i in claim.items}, "none": bool(claim.charge) and not claim.items,
        "suggested": ",".join(str(pk) for pk in suggest(claim, items, s.suggest_items)), "none_value": NONE,
        "many": s.many_items,
        "usual": [*(_choice(claim, d, s) for d in now), _choice(claim, None, s)], "others": others,
        "other_chosen": any(c["chosen"] for c in others), "now": claim.side}
