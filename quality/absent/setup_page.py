"""«الإعدادات › الحسابات الغايبة»: after how many days someone counts as absent, and the alerts sent."""
from django import forms
from django.contrib import messages
from django.shortcuts import redirect, render

from ..models import AbsentSettings
from ..permissions import require, role_choices

BASIC = ["enabled", "days", "only_with_work"]
MORE = ["repeat_days", "check_hours", "skip_jobs"]   # under «اختيارات أكتر»


class AbsentForm(forms.ModelForm):
    skip_jobs = forms.MultipleChoiceField(label="وظايف مش بنتابعها", required=False,
                                          widget=forms.CheckboxSelectMultiple)

    class Meta:
        model = AbsentSettings
        fields = [*BASIC, *MORE]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["skip_jobs"].choices = role_choices()
        for field in self.fields.values():
            if isinstance(field, forms.IntegerField):
                field.widget.attrs.update({"class": "input num", "inputmode": "numeric"})


@require("users.edit")
def absent_settings(request):
    s = AbsentSettings.get()
    form = AbsentForm(request.POST or None, instance=s)
    if request.method == "POST" and form.is_valid():
        form.save()
        # checked again within a minute, so the change shows at once
        AbsentSettings.objects.filter(pk=s.pk).update(last_check=None)
        messages.success(request, "اتحفظت الإعدادات. الحسابات هتتراجع بيها خلال دقيقة.")
        return redirect("absent_settings")
    return render(request, "quality/absent/settings.html", {
        "form": form, "basic": [form[n] for n in BASIC], "more": [form[n] for n in MORE],
        "more_wrong": any(form[n].errors for n in MORE)})
