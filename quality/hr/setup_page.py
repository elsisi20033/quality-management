"""«الإعدادات › الشهادات الصحية وربط الـHR»: the HR system's address and key, which branch is which, and the list."""
from django import forms
from django.contrib import messages
from django.db.models import Count, Q
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from ..models import Branch, HrBranch, HrEmployee, HrSettings, Item, report_types
from ..permissions import require
from ..spelling import secret
from .sync import sync

LINK = ["enabled", "address", "api_key"]
LIST = ["item", "auto_rate", "absent_days"]
MORE = ["ranks", "sync_minutes", "wait_seconds"]   # «اختيارات أكتر»


class HrForm(forms.ModelForm):
    drop_key = forms.BooleanField(label="امسح المفتاح", required=False)

    class Meta:
        model = HrSettings
        fields = [*LINK, *LIST, *MORE]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # the key is never sent back to the page: empty = the saved one stays
        self.fields["api_key"] = forms.CharField(
            label="مفتاح الـAPI", required=False, max_length=300, widget=forms.PasswordInput(attrs={
                "dir": "ltr", "autocomplete": "new-password",
                "placeholder": "محفوظ، اكتب هنا لو هتغيّره" if self.instance.api_key else "الصق المفتاح"}))
        self.fields["address"].widget.attrs.update({"dir": "ltr", "placeholder": "https://hr.example.com"})
        # the names fit an item that is «there / not there», as a checklist's are
        checklists = [key for key, t in report_types().items() if t.checklist]
        self.fields["item"].queryset = Item.objects.filter(active=True, kind__in=checklists)
        self.fields["ranks"].widget.attrs["rows"] = 10
        for form_field in self.fields.values():
            if not isinstance(form_field, forms.BooleanField):
                form_field.widget.attrs["class"] = "input"
            if isinstance(form_field, forms.IntegerField):
                form_field.widget.attrs.update({"class": "input num", "inputmode": "numeric"})

    def clean_address(self):
        address = self.cleaned_data["address"].strip().rstrip("/")
        if address and not address.startswith("https://"):   # the key and the names travel on it
            raise forms.ValidationError("العنوان لازم يبدأ بـ https")
        return address

    def clean_api_key(self):
        key = self.cleaned_data["api_key"].strip()
        if key and (not key.isascii() or not key.isprintable() or " " in key):
            raise forms.ValidationError("المفتاح مش صح: الصقه زي ما هو من غير مسافات.")
        return key

    def clean(self):
        data = super().clean()
        typed = data.get("api_key")
        moved = "address" in data and data["address"] != self.initial.get("address")
        if moved and self.initial.get("api_key") and not typed and not data.get("drop_key"):
            # the saved key is never sent to an address it wasn't typed for
            self.add_error("api_key", "غيّرت العنوان: الصق المفتاح تاني.")
        return data

    def save(self, commit=True):
        typed = self.cleaned_data["api_key"]
        self.instance.api_key = ("" if self.cleaned_data["drop_key"] else secret.lock(typed) if typed
                                 else self.initial.get("api_key", ""))
        # only these fields: the clock may be writing the time of its last copy
        self.instance.save(update_fields=self.Meta.fields)
        return self.instance


def _save_branches(post):
    """Which branch here each of the HR system's branches is."""
    here = {str(b.pk): b.pk for b in Branch.objects.all()}
    for hr_branch in HrBranch.objects.all():
        name = f"hr_branch_{hr_branch.pk}"
        if name in post and hr_branch.branch_id != here.get(post[name]):
            hr_branch.branch_id = here.get(post[name])
            hr_branch.save(update_fields=["branch"])


@require("general.edit")
def hr_settings(request):
    form = HrForm(request.POST or None, instance=HrSettings.get())
    if request.method == "POST" and form.is_valid():
        form.save()
        _save_branches(request.POST)
        messages.success(request, "اتحفظت الإعدادات.")
        return redirect("hr_settings")
    saved = HrSettings.get()   # not the form's: a mistake in it leaves its values on its own copy
    people = Count("employees", filter=Q(employees__state__in=HrEmployee.HERE))
    return render(request, "quality/hr/settings.html", {
        "form": form, "saved": saved, "ready": bool(saved.address and saved.api_key),
        "link": [form[n] for n in LINK] + ([form["drop_key"]] if saved.api_key else []),
        "list": [form[n] for n in LIST], "more": [form[n] for n in MORE],
        "more_wrong": any(form[n].errors for n in MORE),
        "hr_branches": HrBranch.objects.annotate(people=people), "branches": Branch.objects.all()})


@require("general.edit")
@require_POST
def hr_sync_now(request):
    """«حدّث دلوقتي»: copies the employees while the person waits, and says what went wrong."""
    problem = sync(HrSettings.get())
    if problem:
        messages.error(request, f"{problem}.")
    else:
        count = HrEmployee.objects.filter(state__in=HrEmployee.HERE).count()
        messages.success(request, f"اتحدّث: \u2068{count}\u2069 موظف.")
    return redirect("hr_settings")
