"""Cleaning what was typed (phone, money, dates and times), which complaints a person may see, and the lists of the
complaint screen."""
import datetime
import re
from decimal import Decimal, InvalidOperation

from django.db.models import Q
from django.shortcuts import get_object_or_404

from ..dates import day_of
from ..models import (
    Branch,
    Complaint,
    ComplaintOption,
    ComplaintResponsible,
    ComplaintType,
)
from ..permissions import allowed_branches, can
from .answering import asked_of



_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫,", "01234567890123456789..")


# a mobile (01xxxxxxxxx) or a landline with its area code (050xxxxxxx, 02xxxxxxxx...)
PHONE_RE = re.compile(r"^(01\d{9}|0[2-9]\d{7,8})$")


def clean_phone(value):
    """Digits only (Arabic digits too), +20 / 0020 dropped: «+20 100 000 0055» -> «01000000055»."""
    d = re.sub(r"\D", "", (value or "").translate(_DIGITS))
    for prefix in ("0020", "20"):
        if d.startswith(prefix) and len(d) in (len(prefix) + 9, len(prefix) + 10):
            d = "0" + d[len(prefix):]
            break
    if len(d) in (9, 10) and d[0] != "0":   # the leading 0 lost (a number column in a sheet)
        d = "0" + d
    return d


def _money(value):
    try:
        q = Decimal((value or "").strip().translate(_DIGITS) or "0")
    except InvalidOperation:
        return None
    return q if q.is_finite() and q >= 0 else None


def _date(value):
    return day_of(value)


def _time(value):
    try:
        return datetime.time.fromisoformat(value) if value else None
    except ValueError:
        return False


def locked(pk):
    """Complaint `pk`, locked till the transaction ends: of two people saving it at once, the second waits and sees
    what the first did."""
    return get_object_or_404(Complaint.objects.select_for_update(of=("self",)).select_related("branch"), pk=pk)


def scoped(user):
    """Complaints this user may open: their branches (plus the ones they recorded themselves, the food-safety
    ones for the quality supervisors of the pool, and the ones put on a department they answer for)."""
    if not user.is_authenticated:
        return Complaint.objects.none()
    q = Q(created_by=user) | Q(pk__in=asked_of(user).values("complaint"))
    if can(user, "complaint.view"):
        q |= Q(branch__in=allowed_branches(user))
    if can(user, "complaint_safety.edit"):   # the food-safety pool: every branch
        q |= Q(safety=True)
    return Complaint.objects.filter(q).select_related("branch", "created_by").prefetch_related(
        "dept_actions__department")


def may_change(user, c):
    """May this person change complaint `c` itself (edit, delete, its photos, the feedback call)? On top of the
    permission: it is on one of their branches, or they recorded it. Seeing it for the food-safety pool or for a
    department isn't enough."""
    return c.created_by_id == user.pk or allowed_branches(user).filter(pk=c.branch_id).exists()


def form_branches(user):
    return allowed_branches(user, Branch.objects.filter(active=True, type="sales"))


# ── the lists, as the complaint screen uses them ───────────────────────────────────────────────────────────────

def options(kind, keep=""):
    """Active choices of a simple list (names), plus `keep` (the value a complaint already has) if it was stopped."""
    names = list(ComplaintOption.objects.filter(kind=kind, active=True).values_list("name", flat=True))
    if keep and keep not in names:
        names.append(keep)
    return names


def flagged(kind):
    return set(ComplaintOption.objects.filter(kind=kind, flag=True).values_list("name", flat=True))


def order_no_channels():
    """The order channels a complaint can't be saved without its order number for («رقم الأوردر مطلوب»)."""
    return set(ComplaintOption.objects.filter(kind="channel", needs_order_no=True).values_list("name", flat=True))


def tree(c=None):
    """The problem types for the form: [{name, capa, safety, note (for the call centre), causes, suggest: {cause: responsible}, max_causes,
    max_resps (how many may be chosen), resps: [{name, dept, driver, agent}]}], active only, plus
    what complaint `c` already has."""
    resps = {r.pk: r for r in ComplaintResponsible.objects.select_related("department")}
    usual = _usual_responsibles()
    out = []
    for t in ComplaintType.objects.prefetch_related("causes", "responsibles"):
        if not t.active and not (c and c.type == t.name):
            continue
        mine = c is not None and c.type == t.name   # a stopped choice the complaint already has stays on its form
        causes = [x.name for x in t.causes.all() if x.active or (mine and x.name in c.all_causes)]
        rs = [resps[r.pk] for r in t.responsibles.all() if r.active or (mine and r.name in c.all_responsibles)]
        allowed = {r.name for r in rs}
        # the responsible the form picks on its own for each cause: the cause's own, else the usual one
        suggest = {}
        for x in t.causes.all():
            name = resps[x.responsible_id].name if x.responsible_id in resps else usual.get((t.name, x.name), "")
            if name in allowed:
                suggest[x.name] = name
        out.append({"name": t.name, "capa": t.opens_capa, "safety": t.safety_pool, "root": t.needs_root,
                    "dept_action": t.asks_dept_action,
                    "note": t.staff_note, "causes": causes,
                    "suggest": suggest, "max_causes": max(t.max_causes, 1), "max_resps": max(t.max_responsibles, 1),
                    "resps": [{"name": r.name, "dept": r.department.name if r.department else "",
                               "driver": r.asks_driver, "agent": r.asks_agent} for r in rs]})
    return out


def _usual_responsibles():
    """{(type, cause): the responsible chosen most often with them} from the complaints already saved."""
    from django.db.models import Count
    best = {}
    for r in (Complaint.objects.values("type", "cause", "responsible").annotate(n=Count("id")).order_by("-n")):
        best.setdefault((r["type"], r["cause"]), r["responsible"])
    return best
