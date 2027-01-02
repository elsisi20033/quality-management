"""The employees' names inside the «الشهادات الصحية» item on the «new report» page, and reading what was marked."""
from dataclasses import dataclass, field

from django.utils import timezone

from ..models import HealthCheck, HrEmployee, HrSettings, week_start
from ..page_memo import once
from .ranks import grouped


@dataclass
class Row:
    """One name on the form."""
    hr_id: int
    name: str
    title: str
    code: str
    state: str
    branch_name: str
    there: bool | None = None
    needed: bool = True      # must be marked before saving
    now: str = ""            # what changed in the HR system since the report was saved

    @property
    def state_label(self):
        return "" if self.state == HrEmployee.WORKS else dict(HrEmployee.STATES)[self.state]


@dataclass
class Marks:
    """What was sent for the item: {hr_id: True / False / None} of every name that was shown, and the names still
    needed."""
    item_id: int
    there: dict = field(default_factory=dict)
    unmarked: list = field(default_factory=list)
    auto: bool = True

    @property
    def any_missing(self):
        return False in self.there.values()

    def rating(self, scale):
        """The item's rating: its best when nobody's certificate is missing, else its problem."""
        if not self.any_missing:
            return scale.top
        return next((v for v in scale.values if scale.is_problem(v)), min(scale.values))


def settings_now():
    return once("hr settings", HrSettings.get)


def form_list(branch, items, date, existing, post=None):
    """What the form shows under the item, or None when it has no names (the link is off, the item isn't in this report,
    the branch isn't linked …). `post`: the marks of a form that is shown again because of a mistake."""
    s = settings_now()
    if not (s.enabled and s.item_id and branch and any(i.pk == s.item_id for i in items)):
        return None
    rows = _rows(branch, s.item_id, date, existing)
    if not rows:
        return None
    for row in rows:
        sent = post.get(f"cert_{row.hr_id}") if post else None
        if sent in ("0", "1"):
            row.there = sent == "1"
    return {"item": s.item_id, "groups": grouped(rows, s.ranks), "total": len(rows), "auto": s.auto_rate,
            "synced_at": s.synced_at}


def _rows(branch, item_id, date, existing):
    saved = _saved_rows(existing, item_id)
    # an old report keeps the people it was made with; this week's also shows whoever joined since
    today = timezone.localdate()
    if existing and week_start(existing.date) != week_start(today):
        return saved
    have = {row.hr_id for row in saved}
    people = (HrEmployee.objects.filter(hr_branch__branch=branch, state__in=HrEmployee.HERE)
              .select_related("hr_branch"))
    return saved + [Row(p.hr_id, p.name, p.title, p.code, p.state, p.hr_branch.name,
                        needed=p.state != HrEmployee.ABSENT and not saved) for p in people if p.hr_id not in have]


def _saved_rows(existing, item_id):
    if not existing:
        return []
    from .saved import what_changed
    checks = list(HealthCheck.objects.filter(line__evaluation=existing, line__item_id=item_id))
    changed = what_changed(checks)
    return [Row(c.hr_id, c.name, c.title, c.code, c.state, c.branch_name, c.there, needed=c.there is not None,
                now=changed.get(c.hr_id, "")) for c in checks]


def _ids(post, name):
    """The employees' numbers of a hidden field (too long a number is no employee's)."""
    return [int(v) for v in post.getlist(name) if v.isascii() and v.isdigit() and len(v) < 18]


def read_marks(post, items):
    """The Marks that were sent, or None when the form had no names (the item is then rated by hand as before)."""
    s = settings_now()
    shown = _ids(post, "cert_seen")
    if not (shown and s.enabled and any(i.pk == s.item_id for i in items)):
        return None
    there = {pk: {"1": True, "0": False}.get(post.get(f"cert_{pk}")) for pk in shown}
    unmarked = [pk for pk in _ids(post, "cert_need") if there.get(pk) is None]
    return Marks(s.item_id, there, unmarked, s.auto_rate)
