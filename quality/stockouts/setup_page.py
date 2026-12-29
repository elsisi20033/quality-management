"""«الإعدادات › لاست المنتجات»: the products to choose from and their groups (products.py), when each
branch closes, how the bar works, and the alerts sent."""
from django import forms
from django.contrib import messages
from django.shortcuts import redirect, render
from django.urls import reverse

from ..models import Branch, MenuProduct, ProductGroup, StockoutSettings
from ..permissions import require
from .products import ACTIONS, grouped

# the fields people change, and the ones under «اختيارات أكتر»
BASIC = ["enabled", "bar_title", "spans", "refresh_seconds"]
MORE = ["can_hide", "bar_products", "back_hours", "past_days", "page_days"]


class StockoutForm(forms.ModelForm):
    class Meta:
        model = StockoutSettings
        fields = [*BASIC, *MORE]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["bar_title"].widget.attrs["class"] = "input"
        self.fields["spans"].widget.attrs.update({"class": "input num", "dir": "ltr"})
        for field in self.fields.values():
            if isinstance(field, forms.IntegerField):
                field.widget.attrs.update({"class": "input num", "inputmode": "numeric"})


class ClosingForm(forms.Form):
    """When each branch closes: one time field per branch, empty = it works 24 hours."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.branches = {f"closes_{b.pk}": b for b in Branch.objects.filter(active=True, type="sales")}
        for name, branch in self.branches.items():
            self.fields[name] = forms.TimeField(
                label=branch.name, required=False, initial=branch.closes_at,
                widget=forms.TimeInput(format="%H:%M", attrs={"type": "time", "class": "input num"}))

    def save(self):
        for name in self.changed_data:
            branch = self.branches[name]
            branch.closes_at = self.cleaned_data[name]
            branch.save(update_fields=["closes_at"])


@require("stockout_settings.edit")
def stockout_settings(request):
    action = request.POST.get("action", "")
    if action in ACTIONS:
        do, place = ACTIONS[action]
        do(request)
        return redirect(reverse("stockout_settings") + "#" + place)
    closing = ClosingForm(request.POST if action == "closing" else None)
    if action == "closing" and closing.is_valid():
        closing.save()
        messages.success(request, "اتحفظت مواعيد القفل.")
        return redirect(reverse("stockout_settings") + "#closing")
    form = StockoutForm(request.POST if request.method == "POST" and not action else None, instance=StockoutSettings.get())
    if form.is_bound and form.is_valid():
        form.save()
        messages.success(request, "اتحفظت إعدادات لاست المنتجات.")
        return redirect("stockout_settings")
    return render(request, "quality/stockouts/settings.html", {
        "form": form, "closing": closing, "basic": [form[name] for name in BASIC], "more": [form[name] for name in MORE],
        "more_wrong": any(form[name].errors for name in MORE), "count": MenuProduct.objects.count(),
        "products": grouped(MenuProduct.objects.all()), "groups": ProductGroup.objects.all()})
