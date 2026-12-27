"""«الإعدادات › لاست المنتجات»: the products to choose from, when each branch closes, how the bar works, and the alerts sent."""
from django import forms
from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models import Max
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from .. import undo
from ..models import Branch, MenuProduct, StockoutSettings
from ..permissions import require

# the fields people change, and the ones under «اختيارات أكتر»
BASIC = ["enabled", "bar_title", "spans", "refresh_seconds"]
MORE = ["bar_products", "back_hours", "page_days"]
LONGEST_NAME = MenuProduct._meta.get_field("name").max_length
BIGGEST_ORDER = 9999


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


def _clean_name(text):
    return " ".join(text.split())[:LONGEST_NAME]


def _add(request):
    """Every line of the box is a product; the ones there already are left as they are."""
    names = list(dict.fromkeys(filter(None, map(_clean_name, request.POST.get("names", "").splitlines()))))
    there = set(MenuProduct.objects.filter(name__in=names).values_list("name", flat=True))
    new = [name for name in names if name not in there]
    last = MenuProduct.objects.aggregate(last=Max("order"))["last"] or 0
    for place, name in enumerate(new, last + 1):
        MenuProduct.objects.create(name=name, order=place)
    if not names:
        messages.error(request, "اكتب اسم منتج واحد على الأقل.")
    elif new:
        kept = f" و{len(there)} كانوا موجودين قبل كده" if there else ""
        messages.success(request, f"اتضاف {len(new)} منتج{kept}.")
    else:
        messages.info(request, "المنتجات دي موجودة قبل كده.")


def _save(request, product):
    name, order = _clean_name(request.POST.get("name", "")), request.POST.get("order", "")
    if not name:
        messages.error(request, "الاسم مطلوب.")
        return
    product.name, product.active = name, bool(request.POST.get("active"))
    if order.isdecimal():
        product.order = min(int(order), BIGGEST_ORDER)
    try:
        with transaction.atomic():
            product.save()
        messages.success(request, f"اتحفظ «{name}».")
    except IntegrityError:
        messages.error(request, f"«{name}» موجود قبل كده.")


@require("stockout_settings.edit")
def stockout_settings(request):
    action = request.POST.get("action", "")
    if action == "add":
        _add(request)
    elif action in ("save", "delete"):
        product = get_object_or_404(MenuProduct, pk=request.POST.get("pk"))
        if action == "save":
            _save(request, product)
        else:
            product.delete()   # the log keeps its name
            undo.deleted(request, f"اتمسح «{product.name}».")
    if action in ("add", "save", "delete"):
        return redirect(reverse("stockout_settings") + "#products")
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
        "more_wrong": any(form[name].errors for name in MORE), "products": MenuProduct.objects.all()})
