"""«الإعدادات › البلاغات»: the maintenance department, the operations claims, the visit, the hours of each urgency and the alerts."""
from django import forms
from django.contrib import messages
from django.shortcuts import redirect, render

from ..models import ClaimSettings, ClaimUrgency, Department, Item, report_types
from ..permissions import require

# (icon, title, the fields people change, the ones under «اختيارات أكتر»)
SECTIONS = [
    ("🛠", "الأساسي", ["enabled", "department"], ["need_photo", "max_photos"]),
    ("⚙️", "بلاغات التشغيل", ["ops_on", "ops_departments"], ["approve_hours"]),
    ("📋", "في الزيارة", ["quality_decides", "score_on", "ops_score_on", "kinds"], ["evidence_item", "evidence_days"]),
    ("⏱", "التأخير", ["escalate_hours"], ["working_days"]),
]


class ClaimForm(forms.ModelForm):
    kinds = forms.MultipleChoiceField(label="في تقارير", required=False, widget=forms.CheckboxSelectMultiple)

    class Meta:
        model = ClaimSettings
        widgets = {"ops_departments": forms.CheckboxSelectMultiple}
        fields = [name for _, _, basic, more in SECTIONS for name in (*basic, *more)]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["kinds"].choices = [(k, t.label) for k, t in report_types().items() if not t.by_chain]
        self.fields["department"].queryset = Department.working()
        self.fields["department"].label_from_instance = lambda d: d.full_name   # «الصيانة (تحت التشغيل)»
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
        return data

    def sections(self):
        """The sections for the page, with the bound fields."""
        return [{"icon": icon, "title": title, "basic": [self[n] for n in basic], "more": [self[n] for n in more],
                 "more_wrong": any(self[n].errors for n in more)} for icon, title, basic, more in SECTIONS]


UrgencyForms = forms.modelformset_factory(
    ClaimUrgency, fields=["name", "hours", "tone", "active"], extra=1, can_delete=True,
    widgets={"name": forms.TextInput(attrs={"class": "input", "placeholder": "درجة جديدة"}),
             "hours": forms.NumberInput(attrs={"class": "input num", "inputmode": "numeric"}),
             "tone": forms.Select(attrs={"class": "input"})})


@require("claim_settings.edit")
def claim_settings(request):
    form = ClaimForm(request.POST or None, instance=ClaimSettings.get())
    urgencies = UrgencyForms(request.POST or None, queryset=ClaimUrgency.objects.all(), prefix="u")
    if request.method == "POST" and form.is_valid() and urgencies.is_valid():
        form.save()
        urgencies.save()
        messages.success(request, "اتحفظت إعدادات البلاغات.")
        return redirect("claim_settings")
    return render(request, "quality/claims/settings.html", {
        "form": form, "sections": form.sections(), "urgencies": urgencies})
