"""«خطوات الاعتماد» of one kind of claim: its approval, its department's work and the branch's word (ClaimPolicy).
It sits beside the reports' approval settings (approval/settings_page.py)."""
from django import forms
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.http import Http404
from django.shortcuts import redirect, render

from ..models import Claim, ClaimPolicy, report_types
from ..permissions import can, require, role_of, roles

# (title, its fields)
STEPS = [("الاعتماد", ["approve", "urgent_skips", "approve_hours", "jobs"]),
         ("التنفيذ", ["escalate_hours", "photo_after"]),
         ("تأكيد الفرع", ["branch_confirms"])]


def approver_jobs(chosen=()):
    """The jobs to choose from: those of whoever may approve a claim now, and the ones chosen before."""
    users = get_user_model().objects.filter(is_active=True).select_related("profile")
    holders = {role_of(u) for u in users if can(u, "claim.approve")}
    return [(code, r.name) for code, r in roles().items()
            if code != "admin" and (code in holders or code in chosen or "claim.approve" in r.caps)]


class ClaimPolicyForm(forms.ModelForm):
    jobs = forms.MultipleChoiceField(required=False, widget=forms.CheckboxSelectMultiple)

    class Meta:
        model = ClaimPolicy
        fields = [name for _, names in STEPS for name in names]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        field = ClaimPolicy._meta.get_field("jobs")
        self.fields["jobs"].label, self.fields["jobs"].help_text = field.verbose_name, field.help_text
        self.fields["jobs"].choices = approver_jobs(self.instance.jobs)
        if self.instance.kind == "operations":   # always approved: whoever approves it picks its department
            del self.fields["approve"], self.fields["urgent_skips"]
        for name in ("approve_hours", "escalate_hours"):
            self.fields[name].widget.attrs.update({"class": "input num", "inputmode": "numeric"})

    def steps(self):
        return [{"title": title, "rows": [{"f": self[n]} for n in names if n in self.fields]} for title, names in STEPS]


@require("claim_settings.edit")
def claim_policy(request, kind):
    if kind not in dict(Claim.KINDS):
        raise Http404
    form = ClaimPolicyForm(request.POST or None, instance=ClaimPolicy.get(kind))
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "اتحفظت خطوات الاعتماد. بتتطبق على البلاغات من دلوقتي.")
        return redirect("claim_policy", kind)
    return render(request, "quality/claims/policy.html", {
        "form": form, "kind": kind, "kind_label": dict(Claim.KINDS)[kind], "claim_kinds": Claim.KINDS,
        "reports": [(k, t.label) for k, t in report_types().items()] if can(request.user, "approval_settings.view") else []})
