"""Copying the HR system's branches and employees here. The pages read the copy, so they never wait for the HR system."""
import datetime
import logging
import re

from django.conf import settings as django_settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from ..models import Branch, HrBranch, HrEmployee, HrSettings
from .client import HrError, get_all
from .states import on_leave, stopped_coming

log = logging.getLogger(__name__)

LETTERS = str.maketrans("أإآةى", "اااهي")
FIELDS = ["code", "name", "title", "hr_branch", "state"]


def sync_soon(now=None):
    """Called every minute by the clock (reminders.run_soon): copies when it is time."""
    if not getattr(django_settings, "REMINDERS_ENABLED", True):
        return
    s = HrSettings.get()
    if not (s.enabled and s.address and s.api_key):
        return
    now = now or timezone.now()
    old = now - datetime.timedelta(minutes=s.sync_minutes)
    # whoever writes the time first does it: two processes never copy together
    if HrSettings.objects.filter(Q(tried_at=None) | Q(tried_at__lte=old), pk=s.pk).update(tried_at=now):
        sync(s)


def sync(s):
    """Copies now. Returns what went wrong ("" when nothing did); the old copy stays when the HR system doesn't answer."""
    try:
        rows = get_all(s, "employees", status="all")
        if not rows:   # a key that sees nobody: better the old copy than an empty one
            raise HrError("صاحب المفتاح مش شايف أي موظف")
        today = timezone.localdate()
        leave, absent = on_leave(s, today), stopped_coming(s, today)
        with transaction.atomic():
            _keep(rows, leave or set(), absent or set())
    except HrError as e:
        problem = str(e)
    except (KeyError, TypeError):
        log.exception("the HR system's answer has another shape")
        problem = "رد سيستم الـHR مش مفهوم"
    else:
        hidden = [name for name, seen in (("الإجازات", leave), ("الحضور", absent)) if seen is None]
        note = f"المفتاح مش شايف {' ولا '.join(hidden)}، فالحالات دي مش هتظهر." if hidden else ""
        HrSettings.objects.filter(pk=s.pk).update(synced_at=timezone.now(), problem=note)
        return ""
    HrSettings.objects.filter(pk=s.pk).update(problem=problem)
    return problem


def _keep(rows, leave, absent):
    branches = _keep_branches(rows)
    known = {e.hr_id: e for e in HrEmployee.objects.select_for_update()}
    new, changed = [], []
    for row in rows:
        old = known.pop(row["id"], None)
        left = row["status"] != "active"
        if left and old is None:
            continue   # left before the link started: nothing here is about them
        person = old or HrEmployee(hr_id=row["id"])
        before = [getattr(person, f"{f}_id" if f == "hr_branch" else f) for f in FIELDS]
        person.code, person.name = (row["code"] or "")[:30], row["name"][:150]
        person.title = (row["title"] or "")[:100]
        person.hr_branch = branches[row["branch"]["id"]]
        person.state = (HrEmployee.LEFT if left else HrEmployee.LEAVE if row["id"] in leave
                        else HrEmployee.ABSENT if row["id"] in absent else HrEmployee.WORKS)
        after = [getattr(person, f"{f}_id" if f == "hr_branch" else f) for f in FIELDS]
        if old is None:
            new.append(person)
        elif before != after:
            changed.append(person)
    HrEmployee.objects.bulk_create(new)
    HrEmployee.objects.bulk_update(changed, FIELDS)
    HrEmployee.objects.filter(hr_id__in=list(known)).update(state=HrEmployee.GONE)   # no longer in the answer


def _keep_branches(rows):
    """{the HR system's branch id: HrBranch}. A new one is matched with the branch of the same name here; after that the
    settings page decides."""
    names = {row["branch"]["id"]: row["branch"]["name"][:150] for row in rows}
    known = {b.hr_id: b for b in HrBranch.objects.all()}
    here = {plain(b.name): b for b in Branch.objects.all()}
    for hr_id, name in names.items():
        if hr_id not in known:
            known[hr_id] = HrBranch.objects.create(hr_id=hr_id, name=name, branch=here.get(plain(name)))
        elif known[hr_id].name != name:
            known[hr_id].name = name
            known[hr_id].save(update_fields=["name"])
    return known


def plain(name):
    """A branch's name as it is compared: «فرع الجامعة» and «الجامعه» are the same."""
    return re.sub(r"^فرع\s+", "", " ".join(name.translate(LETTERS).split()))
