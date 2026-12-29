"""The quality team's decision on a claim: the items of the reports it affects, and who its score counts on (the branch
or a department). It runs beside the repair: the department works on the claim meanwhile. A claim that still waits for
its first answer goes to the department it counts on, which answers it (`hand_over`, a setting)."""
from django.db import transaction
from django.utils import timezone

from ..models import ClaimSettings, Department, items_for_type, rtype
from .common import handler_id
from .flow import answer_by, log
from .telling import tell


def items_by_report(branch, s=None):
    """The branch's items to choose from: [(the report, [(section, [items])])]. Another department's are left out: their
    score isn't the branch's."""
    reports = []
    for kind in (s or ClaimSettings.get()).kinds or []:
        sections = {}
        for item in items_for_type(branch.type, kind):
            if not item.department_id:
                sections.setdefault(item.section or "بدون قسم", []).append(item)
        if sections:
            reports.append((rtype(kind), list(sections.items())))
    return reports


def item_groups(branch, s=None):
    """The same items as one list of groups, for a drop-down list: [(title, [items])]."""
    return [(f"{report.name} — {section}", items) for report, sections in items_by_report(branch, s)
            for section, items in sections]


def find_item(groups, picked):
    """The item whose id was picked from `groups` (text from a form), or None."""
    return next((i for _, items in groups for i in items if str(i.pk) == picked), None)


def charge_departments():
    """The departments a claim's score may count on: any that work, not only the one repairing it."""
    return list(Department.working())


@transaction.atomic
def decide(claim, user, items, dept, note=""):
    """Saves the decision: `items` (empty: no item is affected) and `dept` (None: it counts on the branch). Reports
    already saved stay as they are."""
    claim.item, claim.charge, claim.charge_dept = items[0] if items else None, "dept" if dept else "branch", dept
    claim.charged_at, claim.charged_by = timezone.now(), user
    claim.save()
    claim.more_items.set(items[1:])
    names = "، ".join(i.label for i in items) if len(items) > 1 else items[0].name if items else "مفيش بند متأثر"
    log(claim, user, f"الجودة حددت: يتحمّل على {claim.charged_to} · {'البنود' if len(items) > 1 else 'البند'}: {names}"
                     + (f" · {note}" if note else ""))
    tell(claim, "charged", skip=user, التحميل=claim.charged_to, البند=names[:150])
    hand_over(claim, user)


def moves_to(claim, dept, s=None):
    """The department `claim` moves to when it counts on `dept` (None: the branch), or None when it stays where it is.
    Only while it waits for a first answer: a department that set a date or is working on it keeps it. A maintenance claim
    put on the branch is maintenance's again; an operations one stays where it was sent."""
    s = s or ClaimSettings.get()
    answers = dept or (s.department if claim.is_maintenance else claim.dept)
    if not s.charge_moves or claim.state != "new" or answers is None or answers.pk == handler_id(claim, s):
        return None
    return answers


def hand_over(claim, user):
    """Sends the claim to the department it counts on, whose time to answer starts now."""
    s = ClaimSettings.get()
    dept = moves_to(claim, claim.charge_dept, s)
    if dept is None:
        return
    before = claim.side
    tell(claim, "handed_over", skip=user, **{"الإدارة الجديدة": dept.name})   # while it is still theirs
    claim.dept = None if claim.is_maintenance and dept.pk == s.department_id else dept   # None: maintenance itself
    claim.deadline, claim.late_step = answer_by(claim, timezone.now()), 0
    claim.save()
    log(claim, user, f"البلاغ اتحوّل من {before} لإدارة {dept.name}، وهي اللي ترد عليه")
    tell(claim, "new", skip=user)
