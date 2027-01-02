"""The marks kept with a report (HealthCheck), and showing them: who had a certificate that day, and where each person is
in the HR system now."""
from ..models import HealthCheck, HrEmployee
from .form_list import settings_now
from .ranks import grouped


def save_marks(line, marks):
    """Keeps the marks on the item's line. Whoever was kept before keeps that day's name, job and branch."""
    kept = {c.hr_id: c for c in line.health_checks.all()}
    people = {p.hr_id: p for p in HrEmployee.objects.filter(hr_id__in=list(marks.there)).select_related("hr_branch")}
    new = []
    for hr_id, there in marks.there.items():
        if hr_id in kept:
            if kept[hr_id].there != there:
                kept[hr_id].there = there
                kept[hr_id].save(update_fields=["there"])
        elif hr_id in people:
            p = people[hr_id]
            new.append(HealthCheck(line=line, hr_id=hr_id, code=p.code, name=p.name, title=p.title,
                                   branch_name=p.hr_branch.name, state=p.state, there=there))
    HealthCheck.objects.bulk_create(new)


def marks_of(evaluation):
    """{hr_id: (item's name, person's name, mark)} for the history of what changed in the report."""
    checks = HealthCheck.objects.filter(line__evaluation=evaluation).select_related("line")
    return {c.hr_id: (c.line.item_name, c.name, c.there) for c in checks}


def what_changed(checks):
    """{hr_id: «دلوقتي في فرع …» / «ساب الشغل» …} for whoever is somewhere else, or something else, in the HR system now."""
    people = HrEmployee.objects.filter(hr_id__in=[c.hr_id for c in checks]).select_related("hr_branch") if checks else []
    now = {p.hr_id: p for p in people}
    out = {}
    for check in checks:
        person = now.get(check.hr_id)
        if person is None:
            continue
        said = []
        if person.hr_branch.name != check.branch_name:
            said.append(f"دلوقتي في «{person.hr_branch.name}»")
        if person.state != check.state:
            said.append("رجع الشغل" if person.state == HrEmployee.WORKS else f"دلوقتي {person.get_state_display()}")
        if said:
            out[check.hr_id] = "، ".join(said)
    return out


def board(evaluation):
    """What the report's page shows under the item: {line id: {"groups", "have", "missing", "total"}}."""
    checks = list(HealthCheck.objects.filter(line__evaluation=evaluation))
    if not checks:
        return {}
    changed = what_changed(checks)
    lines = {}
    for check in checks:
        check.now = changed.get(check.hr_id, "")
        check.state_label = "" if check.state == HrEmployee.WORKS else check.get_state_display()
        lines.setdefault(check.line_id, []).append(check)
    return {pk: {"groups": grouped(rows, settings_now().ranks), "have": sum(c.there is True for c in rows),
                 "missing": [c for c in rows if c.there is False], "total": len(rows)} for pk, rows in lines.items()}
