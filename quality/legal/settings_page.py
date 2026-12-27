"""«الإعدادات › الشئون القانونية»: the penalties of a ruling with their units, and the endings with no penalty."""
from django import forms
from django.contrib import messages
from django.shortcuts import redirect, render

from ..models import LegalEnding, LegalPenalty
from ..permissions import require


def _text(placeholder=""):
    return forms.TextInput(attrs={"class": "input", "placeholder": placeholder})


class PenaltyForm(forms.ModelForm):
    class Meta:
        model = LegalPenalty
        fields = ["name", "units", "order", "may_be_open", "active"]
        widgets = {"name": _text("عقوبة جديدة"), "units": _text(),
                   "order": forms.NumberInput(attrs={"class": "input num", "inputmode": "numeric"})}

    def clean_units(self):
        units = LegalPenalty(units=self.cleaned_data["units"]).unit_list
        if not units:
            raise forms.ValidationError("اكتب وحدة واحدة على الأقل، زي: جنيه.")
        return "، ".join(units)


PenaltyForms = forms.modelformset_factory(LegalPenalty, form=PenaltyForm, extra=1, can_delete=True)
EndingForms = forms.modelformset_factory(
    LegalEnding, fields=["name", "order", "active"], extra=1, can_delete=True,
    widgets={"name": _text("نهاية جديدة"),
             "order": forms.NumberInput(attrs={"class": "input num", "inputmode": "numeric"})})


@require("legal_data.edit")
def legal_settings(request):
    penalties = PenaltyForms(request.POST or None, queryset=LegalPenalty.objects.all(), prefix="p")
    endings = EndingForms(request.POST or None, queryset=LegalEnding.objects.all(), prefix="e")
    if request.method == "POST" and all([penalties.is_valid(), endings.is_valid()]):
        penalties.save()
        endings.save()
        messages.success(request, "اتحفظت إعدادات الشئون القانونية.")
        return redirect("legal_settings")
    return render(request, "quality/legal/settings.html", {"penalties": penalties, "endings": endings})
