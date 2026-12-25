"""The quality team's decision on a claim: the item of the report it affects, and who its score counts on (the branch
or a department). It runs beside the repair: the department works on the claim meanwhile. A claim that still waits for
its first answer goes to the department it counts on, which answers it (`hand_over`, a setting)."""
from django.db import transaction
from django.utils import timezone

from ..models import ClaimSettings, Department, items_for_type, rtype
from .common import handler_id
from .flow import answer_by, log
from .telling import tell


def item_groups(branch, s=None):
    """The branch's items to choose from, by report and section: [(title, [items])]. Another department's are left
    out: their score isn't the branch's."""
    groups = {}
    for kind in (s or ClaimSettings.get()).kinds or []:
        for item in items_for_type(branch.type, kind):
            if not item.department_id:
                groups.setdefault(f"{rtype(kind).name} — {item.section or 'بدون قسم'}", []).append(item)
    return list(groups.items())


def find_item(groups, picked):
    """The item whose id was picked from `groups` (text from a form), or None."""
    return next((i for _, items in groups for i in items if str(i.pk) == picked), None)


def charge_departments():
    """The departments a claim's score may count on: any that work, not only the one repairing it."""
    return list(Department.working())


@transaction.atomic
def decide(claim, user, item, dept, note=""):
    """Saves the decision: `item` (None: no item is affected) and `dept` (None: it counts on the branch). Reports
    already saved stay as they are."""
    claim.item, claim.charge, claim.charge_dept = item, "dept" if dept else "branch", dept
    claim.charged_at, claim.charged_by = timezone.now(), user
    claim.save()
    item_name = item.name if item else "مفيش بند متأثر"
    log(claim, user, f"الجودة حددت: يتحمّل على {claim.charged_to} · البند: {item_name[:200]}" + (f" · {note}" if note else ""))
    tell(claim, "charged", skip=user, التحميل=claim.charged_to, البند=item_name[:150])
    hand_over(claim, user)


def _answers_now(claim):
    """The department that should answer `claim` after the decision: the one it counts on. A maintenance claim left on the
    branch is maintenance's again; an operations one stays where it was sent."""
    if claim.charge_dept:
        return claim.charge_dept
    return ClaimSettings.get().department if claim.is_maintenance else claim.dept


def hand_over(claim, user):
    """Sends the claim to the department it counts on, whose time to answer starts now. Only while it waits for a first
    answer: a department that set a date or is working on it keeps it."""
    s, dept = ClaimSettings.get(), _answers_now(claim)
    if not s.charge_moves or claim.state != "new" or dept is None or dept.pk == handler_id(claim, s):
        return
    before = claim.side
    tell(claim, "handed_over", skip=user, **{"الإدارة الجديدة": dept.name})   # while it is still theirs
    claim.dept = None if claim.is_maintenance and dept.pk == s.department_id else dept   # None: maintenance itself
    claim.deadline, claim.late_step = answer_by(claim, timezone.now()), 0
    claim.save()
    log(claim, user, f"البلاغ اتحوّل من {before} لإدارة {dept.name}، وهي اللي ترد عليه")
    tell(claim, "new", skip=user)
