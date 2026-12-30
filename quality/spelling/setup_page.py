"""«الإعدادات › تصحيح الكتابة»: on or off, where, the services and their keys, and trying them."""
from django import forms
from django.contrib import messages
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from ..models import SpellingSettings
from ..permissions import require
from . import secret, services
from .places import PLACES

BASIC = ["enabled", "places", "first", "minor"]
MORE = ["keep_words", "wait_seconds", "save_wait", "rest_minutes", "gemini_model", "groq_model"]   # «اختيارات أكتر»
KEYS = ["gemini_key", "groq_key"]
SAMPLE = "العميله استلمت الاوردر وبرجاء سرعة تفيذ الطلب"   # made up, for «جرّب المفاتيح»


class SpellingForm(forms.ModelForm):
    places = forms.MultipleChoiceField(label="يشتغل فين", required=False, widget=forms.CheckboxSelectMultiple,
                                       choices=[(key, name) for key, (name, _) in PLACES.items()])
    drop_gemini = forms.BooleanField(label="امسح مفتاح Gemini", required=False)
    drop_groq = forms.BooleanField(label="امسح مفتاح Groq", required=False)

    class Meta:
        model = SpellingSettings
        fields = [*BASIC, *MORE, *KEYS]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in KEYS:   # never sent back to the page: empty = the saved one stays
            self.fields[name] = forms.CharField(label=self.fields[name].label, required=False, max_length=300, widget=forms.PasswordInput(
                attrs={"class": "input", "dir": "ltr", "autocomplete": "new-password",
                       "placeholder": "محفوظ، اكتب هنا لو هتغيّره" if getattr(self.instance, name) else "الصق المفتاح"}))
        self.fields["keep_words"].widget.attrs.update({"class": "input", "rows": 3})
        for name, field in self.fields.items():
            if isinstance(field, forms.IntegerField):
                field.widget.attrs.update({"class": "input num", "inputmode": "numeric"})
            elif name in ("first", "gemini_model", "groq_model"):
                field.widget.attrs["class"] = "input"

    def _key(self, service):
        """The key to keep: the new one (encrypted), none, or the one saved before."""
        if self.cleaned_data.get(f"drop_{service}"):
            return ""
        typed = self.cleaned_data[f"{service}_key"].strip()
        return secret.lock(typed) if typed else self.initial.get(f"{service}_key", "")

    def clean_gemini_key(self):
        return self._ascii("gemini_key")

    def clean_groq_key(self):
        return self._ascii("groq_key")

    def _ascii(self, name):
        """A key goes in a request's header: only plain letters, no spaces."""
        key = self.cleaned_data[name].strip()
        if key and (not key.isascii() or not key.isprintable() or " " in key):
            raise forms.ValidationError("المفتاح مش صح: الصقه زي ما هو من غير مسافات.")
        return key

    def save(self, commit=True):
        self.instance.gemini_key, self.instance.groq_key = self._key("gemini"), self._key("groq")
        return super().save(commit)


@require("general.edit")
def spelling_settings(request):
    s = SpellingSettings.get()
    form = SpellingForm(request.POST or None, instance=s)
    if request.method == "POST" and form.is_valid():
        form.save()
        services.wake()
        messages.success(request, "اتحفظت الإعدادات.")
        return redirect("spelling_settings")
    saved = SpellingSettings.get()   # not the form's: a mistake in it leaves its values on `s`
    return render(request, "quality/spelling/settings.html", {
        "form": form, "basic": [form[n] for n in BASIC], "more": [form[n] for n in MORE],
        "keys": [(form[f"{k}_key"], form[f"drop_{k}"] if getattr(saved, f"{k}_key") else None) for k in services.ADDRESS],
        "any_key": bool(saved.gemini_key or saved.groq_key), "more_wrong": any(form[n].errors for n in MORE)})


@require("general.edit")
@require_POST
def spelling_try(request):
    """«جرّب المفاتيح»: each service is asked about a made-up sentence, and says whether it answered."""
    s = SpellingSettings.get()
    services.wake()
    names = dict(SpellingSettings.SERVICES)
    for service in services.order(s):
        try:
            services.ask_one(s, service, SAMPLE)
            messages.success(request, f"{names[service]}: شغال.")
        except services.Unavailable as e:
            messages.error(request, f"{names[service]}: {e}.")
    return redirect("spelling_settings")
