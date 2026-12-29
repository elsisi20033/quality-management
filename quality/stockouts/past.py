"""«سجّل لاست خلص»: writing down products that were out before and are available again: which ones, in which branch, from
when to when. Nobody is told and the bar doesn't show them: they only go into the log and its totals."""
import datetime

from django import forms
from django.contrib import messages
from django.db import transaction
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.http import urlencode
from django.views.decorators.http import require_POST

from ..models import Branch, MenuProduct, Stockout, StockoutSettings
from ..permissions import require
from .common import form_branches, settings


class MomentInput(forms.DateTimeInput):
    """The phone's own box for a day and a time."""

    input_type = "datetime-local"

    def __init__(self):
        super().__init__(format="%Y-%m-%dT%H:%M", attrs={"class": "input num"})


class PastForm(forms.Form):
    branch = forms.ModelChoiceField(Branch.objects.none(), label="الفرع", empty_label="اختار الفرع",
                                    widget=forms.Select(attrs={"class": "input"}),
                                    error_messages={"required": "اختار الفرع."})
    product = forms.ModelMultipleChoiceField(MenuProduct.objects.filter(active=True), label="المنتج",
                                             error_messages={"required": "اختار المنتج اللي كان خلصان."})
    started_at = forms.DateTimeField(label="كان خلصان من", widget=MomentInput(),
                                     error_messages={"required": "اكتب خلص إمتى."})
    ended_at = forms.DateTimeField(label="لحد", widget=MomentInput(), error_messages={"required": "اكتب اتوفر إمتى."})

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, auto_id="past_%s", **kwargs)
        self.fields["branch"].queryset = branches = form_branches(user)
        if len(branches) == 1:
            self.fields["branch"].empty_label = None

    def picked(self):
        """The products ticked, as the template compares them."""
        return self["product"].value() or []

    def clean_started_at(self):
        start, days = self.cleaned_data["started_at"], settings().past_days
        if start < timezone.now() - datetime.timedelta(days=days):
            raise forms.ValidationError(f"ينفع تسجل لحد {days} يوم فاتوا بس.")
        return start

    def clean_ended_at(self):
        end = self.cleaned_data["ended_at"]
        if end > timezone.now():
            raise forms.ValidationError("الوقت ده لسه مجاش. لو المنتج لسه خلصان، بلّغ عنه من فوق.")
        return end

    def clean(self):
        data = super().clean()
        start, end = data.get("started_at"), data.get("ended_at")
        if start and end and end <= start:
            self.add_error("ended_at", "لازم يكون بعد وقت ما خلص.")
        elif start and end and data.get("branch") and data.get("product"):
            self._check_overlap(data["branch"], data["product"], start, end)
        return data

    def _check_overlap(self, branch, products, start, end):
        """The same minutes are never counted twice for one product in one branch."""
        others = Stockout.objects.filter(branch=branch, product__in=products, started_at__lt=end)
        others = others.exclude(ended_at__lte=start)   # one still out has no end, so it stays
        names = sorted(set(others.values_list("product__name", flat=True)))
        if names:
            self.add_error("product", f"متسجل قبل كده في {branch.name} في نفس الوقت: {'، '.join(names)}.")

    def save(self, user):
        data = self.cleaned_data
        for product in data["product"]:
            Stockout.objects.create(branch=data["branch"], product=product, product_name=product.name,
                                    started_at=data["started_at"], ended_at=data["ended_at"],
                                    reported_by=user, ended_by=user)


@require_POST
@require("stockout.edit")
def stockout_past(request):
    if not settings().enabled:
        messages.error(request, "التبليغ عن المنتجات الخلصانة مقفول من الإعدادات.")
        return redirect("stockouts")
    with transaction.atomic():
        # one at a time, so pressing the button twice never writes the same thing twice
        StockoutSettings.objects.select_for_update().get(pk=settings().pk)
        form = PastForm(request.POST, user=request.user)
        saved = form.is_valid()
        if saved:
            form.save(request.user)
    if not saved:
        return show_page(request, form)   # the same page with what they wrote and what is wrong
    data = form.cleaned_data
    names = "، ".join(product.name for product in data["product"])
    messages.success(request, f"اتسجل في السجل: {names} في {data['branch'].name}.")
    # the log opens on its day, so they see what they wrote
    day = timezone.localtime(data["started_at"]).date()
    return redirect(f"{reverse('stockouts')}?{urlencode({'from': day, 'to': timezone.localdate()})}#log")


# imported last: page.py needs the form from here
from .page import show_page  # noqa: E402
