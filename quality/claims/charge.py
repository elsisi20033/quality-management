"""The quality team's decision on a claim: the item of the report it affects, and who its score counts on (the branch
or a department). It runs beside the repair: the department works on the claim meanwhile."""
from django.db import transaction
from django.utils import timezone

from ..models import ClaimSettings, Department, items_for_type, rtype
from .flow import log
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
