"""«الإعدادات › البلاغات»: the departments of each kind of claim, the visit, the lists (urgency, staff problems, maintenance types) and
the alerts. The approval of each kind is in policy_page.py."""
from django import forms
from django.contrib import messages
from django.shortcuts import redirect, render

from ..models import Claim, ClaimSettings, ClaimStaffProblem, ClaimUrgency, Department, Item, MaintenanceType, report_types
from ..permissions import require

# (icon, title, the fields people change, the ones under «اختيارات أكتر»)
SECTIONS = [
    ("🛠", "الأساسي", ["enabled", "department"], ["need_photo", "max_photos", "max_problems"]),
    ("⚙️", "بلاغات التشغيل", ["ops_on", "ops_departments"], []),
    ("👥", "بلاغات العمالة", ["staff_on", "hr_department"], []),
    ("📋", "في الزيارة", ["quality_decides", "many_items", "charge_moves", "score_on", "ops_score_on", "kinds"], ["suggest_items", "moved_in_level", "evidence_item", "evidence_days"]),
    ("⏱", "المواعيد", ["working_days"], []),
    ("🏗", "توجيه وتقرير الصيانة", ["sort_remember", "report_note"], ["report_photos", "report_most"]),
]


class ClaimForm(forms.ModelForm):
    kinds = forms.MultipleChoiceField(label="في تقارير", required=False, widget=forms.CheckboxSelectMultiple)

    class Meta:
        model = ClaimSettings
        widgets = {"ops_departments": forms.CheckboxSelectMultiple,
                   "report_note": forms.Textarea(attrs={"class": "input", "rows": 2})}
        fields = [name for _, _, basic, more in SECTIONS for name in (*basic, *more)]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["kinds"].choices = [(k, t.label) for k, t in report_types().items() if not t.by_chain]
        for name in ("department", "hr_department"):
            self.fields[name].queryset = Department.working()
            self.fields[name].label_from_instance = lambda d: d.full_name   # «الصيانة (تحت التشغيل)»
        self.fields["ops_departments"].queryset = Department.working()
        self.fields["evidence_item"].queryset = Item.objects.filter(active=True).order_by("kind", "order")
        for field in self.fields.values():
            if isinstance(field, forms.IntegerField):
                field.widget.attrs.update({"class": "input num", "inputmode": "numeric"})
            elif isinstance(field, forms.ModelChoiceField) and not isinstance(field, forms.ModelMultipleChoiceField):
                field.widget.attrs["class"] = "input"

    def clean(self):
        data = super().clean()
        if (data.get("score_on") or data.get("ops_score_on")) and not data.get("kinds"):
            self.add_error("kinds", "اختار تقرير واحد على الأقل، أو اقفل نقل الدرجة.")
        if data.get("department") and data.get("department") == data.get("hr_department"):
            self.add_error("hr_department", "دي إدارة الصيانة. اختار إدارة تانية للموارد البشرية.")
        return data

    def sections(self):
        """The sections for the page, with the bound fields."""
        return [{"icon": icon, "title": title, "basic": [self[n] for n in basic], "more": [self[n] for n in more],
                 "more_wrong": any(self[n].errors for n in more)} for icon, title, basic, more in SECTIONS]


UrgencyForms = forms.modelformset_factory(
    ClaimUrgency, fields=["name", "hours", "tone", "urgent", "active"], extra=1, can_delete=True,
    widgets={"name": forms.TextInput(attrs={"class": "input", "placeholder": "درجة جديدة"}),
             "hours": forms.NumberInput(attrs={"class": "input num", "inputmode": "numeric"}),
             "tone": forms.Select(attrs={"class": "input"})})


StaffProblemForms = forms.modelformset_factory(
    ClaimStaffProblem, fields=["name", "order", "active"], extra=1, can_delete=True,
    widgets={"name": forms.TextInput(attrs={"class": "input", "placeholder": "نوع جديد"}),
             "order": forms.NumberInput(attrs={"class": "input num", "inputmode": "numeric"})})


MaintenanceTypeForms = forms.modelformset_factory(
    MaintenanceType, fields=["name", "order", "active"], extra=1, can_delete=True,
    widgets={"name": forms.TextInput(attrs={"class": "input", "placeholder": "نوع جديد"}),
             "order": forms.NumberInput(attrs={"class": "input num", "inputmode": "numeric"})})


@require("claim_settings.edit")
def claim_settings(request):
    form = ClaimForm(request.POST or None, instance=ClaimSettings.get())
    urgencies = UrgencyForms(request.POST or None, queryset=ClaimUrgency.objects.all(), prefix="u")
    problems = StaffProblemForms(request.POST or None, queryset=ClaimStaffProblem.objects.all(), prefix="p")
    types = MaintenanceTypeForms(request.POST or None, queryset=MaintenanceType.objects.all(), prefix="m")
    if request.method == "POST" and all([form.is_valid(), urgencies.is_valid(), problems.is_valid(), types.is_valid()]):
        form.save()
        urgencies.save()
        problems.save()
        types.save()
        messages.success(request, "اتحفظت إعدادات البلاغات.")
        return redirect("claim_settings")
    return render(request, "quality/claims/settings.html", {
        "form": form, "sections": form.sections(), "urgencies": urgencies, "problems": problems, "types": types,
        "claim_kinds": Claim.KINDS})
