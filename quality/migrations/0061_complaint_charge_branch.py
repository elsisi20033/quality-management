"""Charging a complaint's compensation on a branch (instead of an employee), and who sees the names of who recorded and
edited a complaint: «complaint_who.view», given to the call-centre and delivery jobs."""
from django.db import migrations, models

WHO_ROLES = ["cs_manager", "cs_supervisor", "delivery_manager", "delivery_supervisor"]
CAP = "complaint_who.view"


def to_branch(apps, schema_editor):
    """What was charged on an «employee» is now charged on a «branch»: the name kept is no branch, so it is cleared
    (the reason and who asked stay, and the complaint's log keeps what was written then)."""
    Complaint = apps.get_model("quality", "Complaint")
    Complaint.objects.filter(charge_to="employee").update(charge_to="branch", charge_branch="")


def back(apps, schema_editor):
    apps.get_model("quality", "Complaint").objects.filter(charge_to="branch").update(charge_to="employee")


def grant(apps, schema_editor):
    Role = apps.get_model("quality", "Role")
    Profile = apps.get_model("quality", "Profile")
    for row in list(Role.objects.filter(code__in=WHO_ROLES)) + list(Profile.objects.filter(role__in=WHO_ROLES)
                                                                     .exclude(caps=None)):
        caps = row.caps if isinstance(row.caps, list) else None
        if caps is not None and CAP not in caps:
            row.caps = caps + [CAP]
            row.save(update_fields=["caps"])


class Migration(migrations.Migration):

    dependencies = [("quality", "0060_complaint_videos")]

    operations = [
        migrations.RenameField("complaint", "charge_employee", "charge_branch"),
        migrations.AlterField("complaint", "charge_branch", models.CharField(
            blank=True, max_length=120, verbose_name="الفرع اللي اتحمّل التعويض")),
        migrations.AlterField("complaint", "charge_reason", models.CharField(
            blank=True, max_length=200, verbose_name="سبب التحميل على الفرع")),
        migrations.AlterField("complaint", "charge_asked_by", models.CharField(
            blank=True, max_length=120, verbose_name="مين طلب التحميل على الفرع")),
        migrations.AlterField("complaint", "charge_to", models.CharField(
            choices=[("dept", "مركز تكلفة الإدارة المسؤولة"), ("branch", "الفرع"), ("care", "إرضاء العملاء")],
            default="dept", max_length=10, verbose_name="التعويض يتحمّل على")),
        migrations.RunPython(to_branch, back),
        migrations.RunPython(grant, migrations.RunPython.noop),
    ]
