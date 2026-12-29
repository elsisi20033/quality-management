"""«الإعدادات › أوردرات العيش»: the times of the orders with their deadlines, the groups and kinds of bread, the numbers, and the
alert sent."""
from django import forms
from django.contrib import messages
from django.core.exceptions import NON_FIELD_ERRORS
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from .. import undo
from ..models import BakeryRound, BakerySettings, BreadGroup, BreadType
from ..permissions import require

# the fields people change, and the ones under «اختيارات أكتر»
BASIC = ["enabled", "alert_pdf", "remind_minutes"]
MORE = ["ahead_hours", "most", "day_start"]


def _time_field():
    return forms.TimeInput(format="%H:%M", attrs={"type": "time", "class": "input num"})


class RoundForm(forms.ModelForm):
    class Meta:
        model = BakeryRound
        fields = ["name", "time", "deadline", "groups", "to_store", "opens_hours", "fixed", "active"]
        widgets = {"time": _time_field(), "deadline": _time_field(), "groups": forms.CheckboxSelectMultiple,
                   "name": forms.TextInput(attrs={"class": "input", "placeholder": "اختياري"}),
                   "opens_hours": forms.TextInput(attrs={"class": "input num", "inputmode": "numeric", "placeholder": "زي الباقي"})}


class GroupForm(forms.ModelForm):
    class Meta:
        model = BreadGroup
        fields = ["name", "order"]
        widgets = {"name": forms.TextInput(attrs={"class": "input"}),
                   "order": forms.TextInput(attrs={"class": "input num", "inputmode": "numeric"})}
        error_messages = {"name": {"unique": "المجموعة دي موجودة قبل كده."}}


class BreadForm(forms.ModelForm):
    class Meta:
        model = BreadType
        fields = ["name", "group", "unit", "order", "active"]
        widgets = {"name": forms.TextInput(attrs={"class": "input"}), "unit": forms.TextInput(attrs={"class": "input"}),
                   "group": forms.Select(attrs={"class": "input"}),
                   "order": forms.TextInput(attrs={"class": "input num", "inputmode": "numeric"})}
        error_messages = {"name": {"unique": "النوع ده موجود قبل كده."}}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["group"].empty_label = "من غير مجموعة"


class NumbersForm(forms.ModelForm):
    class Meta:
        model = BakerySettings
        fields = [*BASIC, *MORE]
        widgets = {"day_start": _time_field()}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if isinstance(field, forms.IntegerField):
                field.widget.attrs.update({"class": "input num", "inputmode": "numeric"})


# what the page keeps a list of: the name in the form → (model, form, its place in the page)
LISTS = {"round": (BakeryRound, RoundForm, "rounds"), "group": (BreadGroup, GroupForm, "groups"),
         "bread": (BreadType, BreadForm, "breads")}


def _called(row):
    return f"أوردر {row.label}" if isinstance(row, BakeryRound) else f"«{row.name}»"


def _change_list(request, model, form_class):
    """Add, save or delete one time or one bread, and say what happened."""
    pk = request.POST.get("pk")
    row = get_object_or_404(model, pk=pk) if pk else None
    if row and request.POST.get("action") == "delete":
        row.delete()   # the closed orders keep their times and names
        undo.deleted(request, f"اتمسح {_called(row)}.")
        return
    form = form_class(request.POST, instance=row)
    if form.is_valid():
        messages.success(request, f"اتحفظ {_called(form.save())}.")
    else:
        messages.error(request, " ".join(
            errors[0] if name == NON_FIELD_ERRORS else f"{form[name].label}: {errors[0]}" for name, errors in form.errors.items()))


@require("bakery_settings.edit")
def bakery_settings(request):
    if request.POST.get("list") in LISTS:
        model, form_class, place = LISTS[request.POST["list"]]
        _change_list(request, model, form_class)
        return redirect(reverse("bakery_settings") + f"#{place}")
    form = NumbersForm(request.POST or None, instance=BakerySettings.get())
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "اتحفظت إعدادات أوردرات العيش.")
        return redirect("bakery_settings")
    s = BakerySettings.get()
    # by the working day: 6 in the morning first, midnight last
    rounds = sorted(BakeryRound.objects.prefetch_related("groups"), key=lambda r: (r.time < s.day_start, r.time))
    unique = {"auto_id": False}   # many small forms in one page: their fields have no ids
    return render(request, "quality/bakery/settings.html", {
        "rounds": [RoundForm(instance=r, **unique) for r in rounds], "new_round": RoundForm(**unique),
        "groups": [GroupForm(instance=g, **unique) for g in BreadGroup.objects.all()], "new_group": GroupForm(**unique),
        "breads": [BreadForm(instance=b, **unique) for b in BreadType.objects.all()], "new_bread": BreadForm(**unique),
        "form": form, "basic": [form[name] for name in BASIC], "more": [form[name] for name in MORE],
        "more_wrong": any(form[name].errors for name in MORE)})
