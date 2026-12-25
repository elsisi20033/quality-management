"""The company's departments (الإدارات): add one, rename it, switch it off or delete it. A department groups jobs in
the organisation chart; which jobs are in it is chosen on each job's page. Each department keeps the permissions a
new job in it starts with. Same permission as the jobs («jobs»)."""
from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render

from .. import undo
from ..complaints import receiving as complaint_departments
from ..models import Department, Item
from ..permissions import FREE_CAPS, all_caps, can, cap_matrix, caps_of, require, role_of


class DepartmentForm(forms.ModelForm):
    class Meta:
        model = Department
        fields = ["name", "icon", "help", "parent", "active", "takes_complaints", "cost_only", "order"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # one level only: a department is put under one that isn't itself under another
        tops = Department.objects.filter(parent__isnull=True, cost_only=False).exclude(pk=self.instance.pk)
        self.fields["parent"].queryset = tops
        self.fields["parent"].empty_label = "إدارة لوحدها"
        self.fields["parent"].widget.attrs["class"] = "input"

    def clean_name(self):
        return " ".join(self.cleaned_data["name"].split())

    def clean_parent(self):
        parent = self.cleaned_data["parent"]
        if parent and self.instance.pk and self.instance.subs.exists():
            raise forms.ValidationError("فيه إدارات تحتها، فماينفعش تبقى هي كمان تحت إدارة.")
        return parent

    def clean(self):
        """A line for costs has no people and no work: nothing may still belong to it."""
        data = super().clean()
        if data.get("cost_only"):
            if data.get("parent"):
                self.add_error("parent", "بند التكلفة مش بيبقى تحت إدارة.")
            if self.instance.pk and (self.instance.jobs.exists() or self.instance.subs.exists()):
                self.add_error("cost_only", "فيها وظايف أو إدارات تحتها: انقلهم الأول.")
            elif self.instance.pk and Item.objects.filter(department=self.instance).exists():
                self.add_error("cost_only", "فيه بنود في التقارير مسؤوليتها عليها: غيّرها الأول من «الفروع والبنود».")
        return data

    def clean_takes_complaints(self):
        """Not switched off while complaints' responsibles still belong to it."""
        on = self.cleaned_data["takes_complaints"]
        problem = "" if on else complaint_departments.why_not_stop(self.instance)
        if problem:
            raise forms.ValidationError(problem)
        return on


@require("jobs.view")
def department_edit(request, pk=None):
    """Add a department (no pk) or change one; the page lists the jobs in it."""
    dept = get_object_or_404(Department, pk=pk) if pk else None
    if request.method == "POST":
        if not can(request.user, "jobs.edit"):
            raise PermissionDenied
        form = DepartmentForm(request.POST, instance=dept)
        if form.is_valid():
            dept = form.save(commit=False)
            dept.caps = _allowed_caps(request.user, request.POST.getlist("caps"), dept.caps if dept.pk else [])
            dept.save()
            if dept.takes_complaints and not dept.complaint_roles:   # just switched on: everyone in it hears of them
                complaint_departments.start(dept)
                dept.save()
            messages.success(request, f"تم حفظ إدارة «{dept.name}».")
            return redirect("org")
    else:
        start = {"order": Department.objects.count()} if dept is None else None
        form = DepartmentForm(instance=dept, initial=start)
    ticked = set(request.POST.getlist("caps")) if request.method == "POST" else set(dept.caps if dept else [])
    return render(request, "quality/department_form.html", {
        "form": form, "obj": dept, "jobs": list(dept.jobs.all()) if dept else [],
        "can_save": can(request.user, "jobs.edit"), **cap_matrix(ticked, caps_of(request.user)),
    })


def _allowed_caps(actor, posted, current):
    """The starting permissions to keep: what was ticked, except that someone who isn't a system admin can't add
    or take away a permission they don't have themselves (the same rule as a job's page)."""
    caps = set(posted) & set(all_caps())
    if role_of(actor) != "admin":
        locked = set(all_caps()) - caps_of(actor) - FREE_CAPS
        caps = (caps - locked) | (set(current) & locked)
    return [c for c in all_caps() if c in caps]


@require("jobs.delete")
def department_delete(request, pk):
    """Delete a department: its jobs stay, with no department (they can be moved to another one). One that complaints
    went to is switched off instead, so their cost centre stays right."""
    dept = get_object_or_404(Department, pk=pk)
    if request.method == "POST":
        used = complaint_departments.used_in(dept)
        if used:
            dept.active = False
            dept.save()
            messages.warning(request, f"إدارة «{dept.name}» موجودة في \u2068{used}\u2069 شكوى، فاتوقفت بدل ما تتمسح.")
            return redirect("org")
        dept.delete()
        undo.deleted(request, f"اتمسحت إدارة «{dept.name}»، ووظايفها بقت من غير إدارة.")
        return redirect("org")
    return redirect("department_edit", pk=pk)
