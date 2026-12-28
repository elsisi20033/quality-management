"""«الإعدادات › أوردرات العيش»: the times of the orders with their deadlines, the kinds of bread, the numbers, and the
alert sent."""
from django import forms
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from .. import undo
from ..models import BakeryRound, BakerySettings, BreadType
from ..permissions import require
from .times import time_words

# the fields people change, and the ones under «اختيارات أكتر»
BASIC = ["enabled", "alert_pdf", "remind_minutes"]
MORE = ["ahead_hours", "most", "day_start"]


def _time_field():
    return forms.TimeInput(format="%H:%M", attrs={"type": "time", "class": "input num"})


class RoundForm(forms.ModelForm):
    class Meta:
        model = BakeryRound
        fields = ["time", "deadline", "fixed", "active"]
        widgets = {"time": _time_field(), "deadline": _time_field()}
        error_messages = {"time": {"unique": "فيه أوردر تاني في نفس الميعاد."}}


class BreadForm(forms.ModelForm):
    class Meta:
        model = BreadType
        fields = ["name", "unit", "order", "active"]
        widgets = {"name": forms.TextInput(attrs={"class": "input"}), "unit": forms.TextInput(attrs={"class": "input"}),
                   "order": forms.TextInput(attrs={"class": "input num", "inputmode": "numeric"})}
        error_messages = {"name": {"unique": "النوع ده موجود قبل كده."}}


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
LISTS = {"round": (BakeryRound, RoundForm, "rounds"), "bread": (BreadType, BreadForm, "breads")}


def _called(row):
    return f"أوردر {time_words(row.time)}" if isinstance(row, BakeryRound) else f"«{row.name}»"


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
        messages.error(request, " ".join(f"{form[name].label}: {errors[0]}" for name, errors in form.errors.items()))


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
    rounds = sorted(BakeryRound.objects.all(), key=lambda r: (r.time < s.day_start, r.time))
    unique = {"auto_id": False}   # many small forms in one page: their fields have no ids
    return render(request, "quality/bakery/settings.html", {
        "rounds": [RoundForm(instance=r, **unique) for r in rounds], "new_round": RoundForm(**unique),
        "breads": [BreadForm(instance=b, **unique) for b in BreadType.objects.all()], "new_bread": BreadForm(**unique),
        "form": form, "basic": [form[name] for name in BASIC], "more": [form[name] for name in MORE],
        "more_wrong": any(form[name].errors for name in MORE)})
