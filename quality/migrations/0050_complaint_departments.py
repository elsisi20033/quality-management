"""Complaint departments: «إدارة التوصيل» gets its own jobs (a delivery manager with delivery-service supervisors under
them); «إدارة التشغيل» is the operations department already in the chart — each branch's operations managers (the
jobs above the branch manager), who can now see the complaints of their branches and review them."""
from django.db import migrations, models

OPS = "@ops"   # the branch's operations managers (complaints.OPS)
DELIVERY_MANAGER = ["view_all", "team.view", "export.view", "analysis.view",
                    "complaint.view", "complaint.edit", "complaint.approve"]
DELIVERY_SUPERVISOR = ["view_all", "complaint.view", "complaint.edit"]
OPS_CAPS = ["complaint.view", "complaint.approve"]


def seed(apps, schema_editor):
    Role = apps.get_model("quality", "Role")
    Profile = apps.get_model("quality", "Profile")
    Dept = apps.get_model("quality", "ComplaintDepartment")

    top = Role.objects.filter(code="admin").first()
    order = (Role.objects.order_by("-order").values_list("order", flat=True).first() or 0) + 1
    made = {}
    for code, name, caps, help_ in (
            ("delivery_manager", "مدير إدارة التوصيل والدليفري", DELIVERY_MANAGER, "شكاوى التوصيل والطيارين"),
            ("delivery_supervisor", "مشرف خدمة توصيل", DELIVERY_SUPERVISOR, "يتابع شكاوى التوصيل")):
        role = Role.objects.filter(code=code).first() or Role.objects.filter(name=name).first()
        if role is None:
            role = Role.objects.create(code=code, name=name, caps=caps, order=order, home="complaints", help=help_,
                                       parent=made.get("delivery_manager", top))
            order += 1
        made[code] = role

    # the operations jobs: everyone between the branch manager and the system admin, except quality (items.edit)
    ops = []
    role = Role.objects.filter(code="branch_manager").select_related("parent").first()
    while role is not None and role.parent_id:
        role = role.parent
        if role.code == "admin":
            break
        if "items.edit" not in (role.caps or []):
            ops.append(role.code)
    for row in list(Role.objects.filter(code__in=ops)) + list(Profile.objects.filter(role__in=ops).exclude(caps=None)):
        caps = row.caps if isinstance(row.caps, list) else None
        if caps is None:
            continue
        new = caps + [c for c in OPS_CAPS if c not in caps]
        if new != caps:
            row.caps = new
            row.save(update_fields=["caps"])

    for name, codes in (("إدارة التشغيل", [OPS]),
                        ("إدارة التوصيل", [made["delivery_manager"].code, made["delivery_supervisor"].code])):
        dept = Dept.objects.filter(name=name).first()
        if dept is None:
            Dept.objects.create(name=name, roles=codes, order=Dept.objects.count())
        elif not dept.roles:
            dept.roles = codes
            dept.save(update_fields=["roles"])


class Migration(migrations.Migration):
    dependencies = [("quality", "0049_complaints")]
    operations = [
        migrations.AddField("complaint", "client_id", models.CharField(max_length=64, blank=True, default="",
                                                                       db_index=True)),
        migrations.RunPython(seed, migrations.RunPython.noop),
    ]
