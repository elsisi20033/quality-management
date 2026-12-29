"""«الإعدادات › توقف العمل»: the reasons to choose from, the numbers, and the alerts sent."""
from django import forms
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from ..models import StoppageReason, StoppageSettings
from ..permissions import require
from ..stockouts.products import delete_row, last_order, save_row

# the fields people change, and the ones under «اختيارات أكتر»
BASIC = ["enabled", "need_reason", "bar_on", "bar_title"]
MORE = ["can_hide", "refresh_seconds", "centre_name", "back_days", "page_days"]


class SettingsForm(forms.ModelForm):
    class Meta:
        model = StoppageSettings
        fields = [*BASIC, *MORE]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("bar_title", "centre_name"):
            self.fields[name].widget.attrs["class"] = "input"
        for field in self.fields.values():
            if isinstance(field, forms.IntegerField):
                field.widget.attrs.update({"class": "input num", "inputmode": "numeric"})


def _save_reason(request, reason):
    reason.needs_note = bool(request.POST.get("needs_note"))
    save_row(request, reason)


def change_reasons(request, action):
    """The buttons of the reasons' list."""
    if action == "add":
        _save_reason(request, StoppageReason(order=last_order(StoppageReason) + 1))
        return
    reason = get_object_or_404(StoppageReason, pk=request.POST.get("pk"))
    if action == "delete":
        delete_row(request, reason)   # the stoppages keep its name
    else:
        reason.active = bool(request.POST.get("active"))
        _save_reason(request, reason)


@require("stoppage_settings.edit")
def stoppage_settings(request):
    action = request.POST.get("action", "")
    if action in ("add", "save", "delete"):
        change_reasons(request, action)
        return redirect(reverse("stoppage_settings") + "#reasons")
    form = SettingsForm(request.POST or None, instance=StoppageSettings.get())
    if form.is_valid():
        form.save()
        messages.success(request, "اتحفظت إعدادات توقف العمل.")
        return redirect("stoppage_settings")
    return render(request, "quality/stoppages/settings.html", {
        "form": form, "basic": [form[name] for name in BASIC], "more": [form[name] for name in MORE],
        "more_wrong": any(form[name].errors for name in MORE), "reasons": StoppageReason.objects.all()})
