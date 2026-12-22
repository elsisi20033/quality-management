"""«الإعدادات › الإنذار المبكر»: when a branch gets a warning, and the alerts sent."""
from django import forms
from django.contrib import messages
from django.shortcuts import redirect, render

from ..models import EarlySettings, report_types
from ..permissions import require

# (icon, title, the fields people change, the ones under «اختيارات أكتر»)
SECTIONS = [
    ("📉", "التقييم نزل", ["score_on", "drop_points", "kinds"], ["recent_visits", "base_visits", "look_back_days"]),
    ("📈", "الشكاوى زادت", ["complaints_on", "complaint_rise", "complaint_days"], ["complaint_min", "complaint_periods"]),
    ("⏱", "المراجعة والتنبيه", ["enabled"], ["check_hours", "quiet_days", "group_over", "ended_days"]),
]


class EarlyForm(forms.ModelForm):
    kinds = forms.MultipleChoiceField(label="التقارير اللي بنتابعها", required=False,
                                      widget=forms.CheckboxSelectMultiple)

    class Meta:
        model = EarlySettings
        fields = [name for _, _, basic, more in SECTIONS for name in (*basic, *more)]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["kinds"].choices = [(k, t.label) for k, t in report_types().items() if not t.by_chain]
        for field in self.fields.values():
            if isinstance(field, forms.IntegerField):
                field.widget.attrs.update({"class": "input num", "inputmode": "numeric"})

    def clean(self):
        data = super().clean()
        if data.get("score_on") and not data.get("kinds"):
            self.add_error("kinds", "اختار تقرير واحد على الأقل، أو اقفل إنذار التقييم.")
        return data

    def sections(self):
        """The sections for the page, with the bound fields."""
        return [{"icon": icon, "title": title, "basic": [self[n] for n in basic], "more": [self[n] for n in more],
                 "more_wrong": any(self[n].errors for n in more)} for icon, title, basic, more in SECTIONS]


@require("early.edit")
def early_settings(request):
    s = EarlySettings.get()
    form = EarlyForm(request.POST or None, instance=s)
    if request.method == "POST" and form.is_valid():
        form.save()
        # checked again within a minute, so the change shows at once
        EarlySettings.objects.filter(pk=s.pk).update(last_check=None)
        messages.success(request, "اتحفظت إعدادات الإنذار المبكر. الفروع هتتراجع بيها خلال دقيقة.")
        return redirect("early_settings")
    return render(request, "quality/early/settings.html", {"form": form, "sections": form.sections()})
