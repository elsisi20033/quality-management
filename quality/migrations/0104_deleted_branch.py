"""«المحذوفات»: photos, corrective actions and department replies deleted before now were kept without a branch, so
people of every branch saw them. Each one gets the branch of the thing it was part of."""
from django.db import migrations

PARENTS = {"evaluation": "Evaluation", "line": "EvaluationLine", "action": "CorrectiveAction",
           "complaint": "Complaint", "claim": "Claim"}


def _branch(apps, rows, fields, depth=0):
    """The branch of a kept row: its own, or its parent's (looked up in the same record first, then in the tables)."""
    if fields.get("branch"):
        return fields["branch"]
    for name, model in PARENTS.items():
        pk = fields.get(name)
        if not pk or depth > 3:
            continue
        kept = rows.get((f"quality.{model.lower()}", pk))
        if kept is None:
            obj = apps.get_model("quality", model)._base_manager.filter(pk=pk).first()
            kept = {f.name: getattr(obj, f.attname) for f in obj._meta.concrete_fields} if obj else {}
        return _branch(apps, rows, kept, depth + 1)
    return None


def fill(apps, schema_editor):
    Deleted = apps.get_model("quality", "DeletedRecord")
    for record in Deleted.objects.filter(branch_id__isnull=True).iterator():
        rows = {(r["model"], r["pk"]): r["fields"] for r in record.objects_data}
        if not record.objects_data:
            continue
        branch = _branch(apps, rows, record.objects_data[0]["fields"])
        if branch:
            Deleted.objects.filter(pk=record.pk).update(branch_id=branch)


class Migration(migrations.Migration):
    dependencies = [("quality", "0103_follow_up_improvements")]
    operations = [migrations.RunPython(fill, migrations.RunPython.noop)]
