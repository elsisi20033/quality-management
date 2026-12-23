"""The page «ترتيب القايمة» (from the menu under the person's name): each person puts the main menu's links in the
order they like. The rules are in main_menu.py; the company's order is on the general settings page."""
from django import forms
from django.contrib import messages
from django.shortcuts import redirect, render

from .general import current
from .main_menu import links, own_order
from .models import Profile
from .order_list import OrderListField
from .permissions import context


def _save(user, order):
    """Keep this person's order ([] = back to the company's)."""
    # an account without a profile (a system admin made from the command line) gets one, with no job by mistake
    profile, _ = Profile.objects.get_or_create(user=user, defaults={"role": "admin" if user.is_superuser else ""})
    profile.menu_order = order
    profile.save(update_fields=["menu_order"])


def menu_order(request):
    if not current().menu_own:
        messages.info(request, "ترتيب القايمة واحد لكل الناس، وبيتغير من الإعدادات.")
        return redirect("home")
    if request.method == "POST" and "reset" in request.POST:
        _save(request.user, [])
        messages.success(request, "رجع ترتيب الشركة.")
        return redirect("menu_order")
    form = forms.Form(request.POST or None)
    mine = links(context(request), request.user)
    form.fields["menu_order"] = OrderListField(choices=[(link["key"], link["label"]) for link in mine], required=False)
    if request.method == "POST" and form.is_valid():
        _save(request.user, form.cleaned_data["menu_order"])
        messages.success(request, "اتحفظ ترتيب القايمة.")
        return redirect("menu_order")
    return render(request, "quality/menu/order.html", {"form": form, "has_own": bool(own_order(request.user))})
