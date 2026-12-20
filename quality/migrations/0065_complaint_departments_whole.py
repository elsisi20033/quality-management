"""A complaint department can now go to a whole department of the organisation chart («dept:<id>»). The delivery and
call-centre complaint departments get theirs added next to the jobs they already had, so a new job put in الدليفري or
الكول سنتر hears of their complaints without ticking it in «إعدادات الشكاوى». Nothing is taken away."""
from django.db import migrations

# complaint department (as named in migration 0049 / 0050) → department of the chart (migration 0062)
LINKS = [("إدارة التوصيل", "الدليفري"), ("إدارة الكول سنتر", "الكول سنتر")]


def link(apps, schema_editor):
    ComplaintDepartment = apps.get_model("quality", "ComplaintDepartment")
    Department = apps.get_model("quality", "Department")
    for complaint_name, dept_name in LINKS:
        cd = ComplaintDepartment.objects.filter(name=complaint_name).first()
        dept = Department.objects.filter(name=dept_name).first()
        if cd is None or dept is None:
            continue
        token = f"dept:{dept.pk}"
        if token not in (cd.roles or []):
            cd.roles = list(cd.roles or []) + [token]
            cd.save(update_fields=["roles"])


def unlink(apps, schema_editor):
    ComplaintDepartment = apps.get_model("quality", "ComplaintDepartment")
    for cd in ComplaintDepartment.objects.all():
        kept = [c for c in cd.roles or [] if not c.startswith("dept:")]
        if kept != (cd.roles or []):
            cd.roles = kept
            cd.save(update_fields=["roles"])


class Migration(migrations.Migration):
    dependencies = [("quality", "0064_capa_steps")]
    operations = [migrations.RunPython(link, unlink)]
