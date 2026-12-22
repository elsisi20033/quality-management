"""One list of departments (2 of 3): each complaint department becomes one of the company's departments:

- the one with its name («إدارة التشغيل» = «التشغيل»), or the whole department it sent its alerts to («إدارة التوصيل»
  → «كل إدارة الدليفري» = «الدليفري»);
- when there's none, or it is already another complaint department's, a new department with its name. Two are never
  joined, so nobody starts to hear of other complaints and each keeps its own cost.

It keeps who heard of its complaints. Every link moves with it: responsibles, complaints (and the department's name
written in them), the filters of the saved reports, and what is in «المحذوفات», so it can still be restored."""
from urllib.parse import parse_qsl, urlencode

from django.db import migrations

# a complaint department that was deleted before this has no department now: its number in «المحذوفات» becomes this
# plus its old one, which no department has
GONE = 1_000_000


def _plain(name):
    """«إدارة التشغيل» and «التشغيل» are the same department."""
    name = " ".join(name.split())
    return name.removeprefix("إدارة ").strip()


def _same_name(old, departments):
    return next((d for d in departments if _plain(d.name) == _plain(old.name)), None)


def _whole_department(old, departments):
    """The department in its list of who is told («dept:<id>»), when there is exactly one."""
    ids = {c[5:] for c in old.roles or [] if c.startswith("dept:")}
    return next((d for d in departments if {str(d.pk)} == ids), None)


def _match(olds, departments):
    """{old id: the department it becomes}; names first, so the closest match wins."""
    out, free = {}, list(departments)
    for find in (_same_name, _whole_department):
        for old in olds:
            found = None if old.pk in out else find(old, free)
            if found:
                out[old.pk] = found
                free.remove(found)
    return out


def _new_department(Department, old):
    name, n = old.name[:80], 2
    while Department.objects.filter(name=name).exists():
        name, n = f"{old.name[:70]} ({n})", n + 1
    return Department(name=name, active=old.active, order=Department.objects.count())


def _new_query(query, names):
    """A saved report's address with the old names in its «الإدارة المسؤولة» filters changed to the new ones."""
    pairs = parse_qsl(query, keep_blank_values=True)
    fields = [v for k, v in pairs if k == "fk"]
    out, n = [], 0
    for key, value in pairs:
        if key == "fv":
            if n < len(fields) and fields[n] == "department":
                value = names.get(value, value)
            n += 1
        out.append((key, value))
    return urlencode(out)


def _move_deleted_row(row, ids, names):
    """One row kept in «المحذوفات», changed in place. Returns whether it changed."""
    fields = row["fields"]
    if row["model"] == "quality.complaintdepartment":
        row["model"], row["pk"] = "quality.department", GONE + row["pk"]
        row["fields"] = {"name": fields["name"][:80], "active": fields.get("active", True),
                         "order": fields.get("order", 0), "takes_complaints": True,
                         "complaint_roles": fields.get("roles") or []}
        return True
    link = {"quality.complaint": "department_ref", "quality.complaintresponsible": "department"}.get(row["model"])
    if link is None:
        return False
    if fields.get(link):
        fields[link] = ids.get(fields[link], GONE + fields[link])
    if row["model"] == "quality.complaint":
        fields["department"] = names.get(fields.get("department"), fields.get("department", ""))
    return True


def _move_deleted(DeletedRecord, ids, names):
    links = {("quality.Complaint", "department_ref_id"), ("quality.ComplaintResponsible", "department_id")}
    for record in DeletedRecord.objects.iterator():
        # a list, not any(): every row must be looked at
        changed = any([_move_deleted_row(row, ids, names) for row in record.objects_data])
        for r in record.relinks:   # the links the delete emptied: [row, the department it had]
            if (r["model"], r["field"]) in links:
                r["rows"] = [[pk, ids.get(old, GONE + old)] for pk, old in r["rows"] if old]
                changed = True
        if changed:
            record.save(update_fields=["objects_data", "relinks"])


def move(apps, schema_editor):
    get = lambda name: apps.get_model("quality", name)
    Department, Complaint = get("Department"), get("Complaint")
    olds = list(get("ComplaintDepartment").objects.order_by("order", "id"))
    match = _match(olds, list(Department.objects.order_by("order", "id")))
    ids, names = {}, {}
    for old in olds:
        dept = match.get(old.pk) or _new_department(Department, old)
        dept.takes_complaints, dept.complaint_roles = True, old.roles or []
        dept.save()
        ids[old.pk], names[old.name] = dept.pk, dept.name
        get("ComplaintResponsible").objects.filter(department_id=old.pk).update(new_department_id=dept.pk)
        Complaint.objects.filter(department_ref_id=old.pk).update(new_department_ref_id=dept.pk)
    for old_name, name in names.items():
        # the lists and the dashboard count by this name: the old and the new one would be two departments
        Complaint.objects.filter(department=old_name).update(department=name)
    for report in get("SavedReport").objects.filter(source="complaints"):
        query = _new_query(report.query, names)
        if query != report.query:
            get("SavedReport").objects.filter(pk=report.pk).update(query=query)
    _move_deleted(get("DeletedRecord"), ids, names)


class Migration(migrations.Migration):
    dependencies = [("quality", "0082_one_department_list")]
    operations = [migrations.RunPython(move, migrations.RunPython.noop)]
