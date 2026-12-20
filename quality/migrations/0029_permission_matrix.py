"""Permissions become a matrix: every part of the system has «يشوف / يعدّل / يمسح», and every report type its own
row with «يعتمد / إجراء تصحيحي» too. Each job and each user with hand-picked permissions is converted from the old
list so that everyone keeps exactly the access they had. Who approves and who writes the corrective action moves
out of «إعدادات الاعتماد» into the matrix; who fills a report type in moves out of the report type's settings.
Jobs and users also get a landing page (the page they open on after login)."""
from django.db import migrations, models

BUILTIN = {"quality": ("branch", "evaluate"), "maintenance": ("branch", "evaluate"), "visit": ("chain", "visit")}


def convert(old, role, ctx):
    """New permissions for a job / user with the old permission list `old`, on job `role`."""
    old = set(old or ())
    has_team = role in ctx["has_team"]
    new = {c for c in ("view_all", "shift") if c in old}
    fills_any = False
    for key, (audience, fill_by, fill_roles) in ctx["types"].items():
        chain = audience == "chain"
        approvers, capa = ctx["approver_roles"].get(key) or [], ctx["capa_roles"].get(key) or []
        acts = {
            "view": ("visit" in old or "view_all" in old or has_team) if chain else True,
            "edit": role in (fill_roles or []) if fill_by == "roles" else fill_by in old,
            "delete": "delete_eval" in old,
            "approve": (role in approvers) if approvers else (has_team if chain else "approve" in old),
            "capa": (role in capa) if capa else "capa" in old,
        }
        fills_any = fills_any or acts["edit"]
        new |= {f"report.{key}.{a}" for a, on in acts.items() if on}
    in_approvers = any(role in (codes or []) for key, codes in ctx["approver_roles"].items()
                       if ctx["types"].get(key, ("branch",))[0] != "chain")
    simple = {
        "pending.view": "approve" in old or "evaluate" in old or in_approvers,
        "visit_date.edit": "change_date" in old,
        "audit.view": "audit" in old,
        "geo.view": "geo" in old,
        "approvals.view": True,
        "approval_settings.view": "approve" in old,
        "approval_settings.edit": "approve" in old,
        "plan.view": has_team or fills_any,
        "plan.edit": has_team,
        "plan.delete": has_team,
        "analysis.view": True,
        "export.view": True,
        "due_watch.view": "due_watch" in old,
        "digest.view": "settings" in old or "view_all" in old,
        "digest.edit": "settings" in old,
        "team.view": has_team,
        "team_map.view": has_team and role in ("admin", "quality_manager"),
    }
    new |= {c for c, on in simple.items() if on}
    for area, cap in (("trash", "trash"), ("branches", "settings"), ("items", "settings"), ("rtypes", "settings"),
                      ("users", "users"), ("jobs", "users"), ("api", "api")):
        if cap in old:
            new |= {f"{area}.view", f"{area}.edit", f"{area}.delete"}
    return sorted(new)


def forward(apps, schema_editor):
    Role = apps.get_model("quality", "Role")
    Profile = apps.get_model("quality", "Profile")
    ReportType = apps.get_model("quality", "ReportType")
    ApprovalPolicy = apps.get_model("quality", "ApprovalPolicy")
    types = {k: (aud, fill, []) for k, (aud, fill) in BUILTIN.items()}
    for t in ReportType.objects.all():
        types[t.key] = (t.audience, t.fill_by, list(t.fill_roles or []))
    ctx = {
        "types": types,
        "has_team": set(Role.objects.filter(children__isnull=False).values_list("code", flat=True)),
        "approver_roles": {p.kind: list(p.approver_roles or []) for p in ApprovalPolicy.objects.all()},
        "capa_roles": {p.kind: list(p.capa_roles or []) for p in ApprovalPolicy.objects.all()},
    }
    for r in Role.objects.all():
        r.caps = convert(r.caps, r.code, ctx)
        r.home = {"quality_manager": "list", "inspector": "entry"}.get(r.code, "")
        r.save(update_fields=["caps", "home"])
    for p in Profile.objects.exclude(caps=None):
        p.caps = convert(p.caps, p.role, ctx)
        p.save(update_fields=["caps"])


class Migration(migrations.Migration):

    dependencies = [
        ("quality", "0028_due_watch_permission"),
    ]

    operations = [
        migrations.AddField(model_name="role", name="home",
                            field=models.CharField(blank=True, max_length=20, verbose_name="الصفحة الأساسية")),
        migrations.AddField(model_name="profile", name="home",
                            field=models.CharField(blank=True, max_length=20, verbose_name="الصفحة الأساسية")),
        migrations.RunPython(forward, migrations.RunPython.noop),
    ]
