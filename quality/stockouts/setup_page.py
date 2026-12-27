"""«الإعدادات › المنتجات الخلصانة»: the products to choose from, how the bar works, and the alerts sent."""
from django import forms
from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models import Max
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from .. import undo
from ..models import MenuProduct, StockoutSettings
from ..permissions import require

# the fields people change, and the ones under «اختيارات أكتر»
BASIC = ["enabled", "bar_title", "refresh_seconds"]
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
        for field in self.fields.values():
            if isinstance(field, forms.IntegerField):
                field.widget.attrs.update({"class": "input num", "inputmode": "numeric"})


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
    form = StockoutForm(request.POST or None, instance=StockoutSettings.get())
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "اتحفظت إعدادات المنتجات الخلصانة.")
        return redirect("stockout_settings")
    return render(request, "quality/stockouts/settings.html", {
        "form": form, "basic": [form[name] for name in BASIC], "more": [form[name] for name in MORE],
        "more_wrong": any(form[name].errors for name in MORE), "products": MenuProduct.objects.all()})
