"""Who gets a copy of each approval alert, in one place (1 of 2): it was kept per report in «إعدادات الاعتماد»
(ApprovalPolicy.routes by step, and rejects_to), and now it is chosen once, in the alert's own settings (AlertSetting),
with another choice only for a report that differs. The quality report's choice becomes the one for all the reports, and
every other report that had something else keeps it as its own, so each alert goes to the same people as before."""
from django.db import migrations

# the old step → (its alerts now, who got a copy when nothing was chosen)
STEPS = {
    "submitted": (["submitted", "resubmitted"], []),
    "returned": (["returned"], []),
    "approved": (["approved"], ["branch_managers", "ops", "sector"]),
    "auto_approved": (["auto_approved"], ["approvers"]),
    "recurring": (["recurring"], ["ops"]),
    "capa_submitted": (["capa_submitted"], ["ops", "sector"]),
    "capa_rejected": (["capa_rejected"], ["ops", "sector"]),
    "capa_auto": (["capa_auto"], ["approvers"]),
    "critical": (["critical"], []),
    "closed": (["closed"], ["branch_managers", "ops", "sector"]),
    "capa_missed": (["capa_missed"], ["ops", "sector"]),
    "overdue": (["overdue_approve", "overdue_fix", "overdue_ops", "overdue_review"], ["approvers"]),
    "dept_late": (["dept_late"], ["ops"]),
    "verify_failed": (["verify_failed"], ["ops"]),
    "capa_habit": (["capa_habit"], ["ops", "sector"]),
}
DEFAULTS = {code: default for codes, default in STEPS.values() for code in codes}
DEFAULTS["rejects_escalation"] = ["sector"]


def _by_alert(policy):
    """Who this report's alerts went to: {alert code: [who]}."""
    routes = policy.routes or {}
    out = {code: routes.get(step, default) for step, (codes, default) in STEPS.items() for code in codes}
    out["rejects_escalation"] = policy.rejects_to
    return out


def move(apps, schema_editor):
    ApprovalPolicy = apps.get_model("quality", "ApprovalPolicy")
    AlertSetting = apps.get_model("quality", "AlertSetting")
    quality = ApprovalPolicy.objects.filter(kind="quality").first()
    everywhere = _by_alert(quality) if quality else DEFAULTS
    for code, to in everywhere.items():
        if to != DEFAULTS[code]:   # an alert with no row goes to its default people
            AlertSetting.objects.update_or_create(key=f"workflow.{code}", defaults={"to": to})
    for policy in ApprovalPolicy.objects.all():
        # a report that never went through approval and nobody set anything for follows the others
        untouched = not policy.enabled and not policy.routes
        policy.routes = {} if untouched else {
            code: to for code, to in _by_alert(policy).items() if to != everywhere[code]}
        policy.save(update_fields=["routes"])


class Migration(migrations.Migration):
    dependencies = [("quality", "0084_drop_complaint_departments")]
    operations = [migrations.RunPython(move, migrations.RunPython.noop)]
