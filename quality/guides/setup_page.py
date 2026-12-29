"""«الإعدادات › فيديوهات الشرح»: the settings and the list of videos, and the page of one video (new, change, delete)."""
from django import forms
from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .. import undo
from ..models import GuideSettings, GuideVideo
from ..permissions import require
from .common import job_choices
from .files import InvalidGuide, check, put_file
from .places import PLACES

SWITCHES = ["home_card", "page_button"]
MORE = ["card_title", "done_percent", "remind_days", "max_mb"]   # under «اختيارات أكتر»


class GuideSettingsForm(forms.ModelForm):
    class Meta:
        model = GuideSettings
        fields = [*SWITCHES, *MORE]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["card_title"].widget.attrs["class"] = "input"
        for field in self.fields.values():
            if isinstance(field, forms.IntegerField):
                field.widget.attrs.update({"class": "input num", "inputmode": "numeric"})


class GuideForm(forms.ModelForm):
    """One video. The file is saved by files.put_file, which also reads its length."""
    upload = forms.FileField(label="ملف الفيديو", required=False,
                             widget=forms.FileInput(attrs={"class": "input", "accept": "video/mp4"}))
    jobs = forms.MultipleChoiceField(label="الوظايف اللي تشوفه", widget=forms.CheckboxSelectMultiple,
                                     error_messages={"required": "اختار وظيفة واحدة على الأقل."})
    places = forms.MultipleChoiceField(label="زرار «شرح الصفحة دي» يظهر في", required=False, choices=PLACES,
                                       widget=forms.CheckboxSelectMultiple)

    class Meta:
        model = GuideVideo
        fields = ["title", "jobs", "places", "for_job", "active", "order"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["jobs"].choices = job_choices()
        self.fields["title"].widget.attrs["class"] = "input"
        self.fields["order"].widget.attrs.update({"class": "input num", "inputmode": "numeric"})

    def clean_upload(self):
        upload = self.cleaned_data["upload"]
        if upload:
            try:
                check(upload)
            except InvalidGuide as e:
                raise forms.ValidationError(str(e)) from e
        elif not self.instance.pk:
            raise forms.ValidationError("اختار ملف الفيديو.")
        return upload

    @transaction.atomic
    def save(self):
        video = super().save(commit=False)
        if self.cleaned_data["upload"]:
            put_file(video, self.cleaned_data["upload"])
        else:
            video.save()
        return video


@require("guide_settings.edit")
def guide_settings(request):
    form = GuideSettingsForm(request.POST or None, instance=GuideSettings.get())
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "اتحفظت إعدادات فيديوهات الشرح.")
        return redirect("guide_settings")
    names = dict(job_choices())
    videos = list(GuideVideo.objects.all())
    for v in videos:
        v.job_names = "، ".join(names[code] for code in v.jobs if code in names) or "محدش"
    return render(request, "quality/guides/settings.html", {
        "form": form, "switches": [{"f": form[n]} for n in SWITCHES], "more": [form[n] for n in MORE],
        "more_wrong": any(form[n].errors for n in MORE),
        "groups": [("فيديوهات الوظايف", [v for v in videos if v.for_job]),
                   ("فيديوهات المواضيع", [v for v in videos if not v.for_job])]})


@require("guide_settings.edit")
def guide_edit(request, pk=None):
    """One video's page; without `pk` it is a new one."""
    video = get_object_or_404(GuideVideo, pk=pk) if pk else None
    if request.method == "POST":
        form = GuideForm(request.POST, request.FILES, instance=video)
        if form.is_valid():
            form.save()
            messages.success(request, "اتحفظ الفيديو.")
            return redirect("guide_settings")
    else:
        last = GuideVideo.objects.order_by("-order").values_list("order", flat=True).first() or 0
        form = GuideForm(instance=video, initial={} if video else {"order": last + 1})
    # read again: a form with a mistake has already changed the title of `video`
    return render(request, "quality/guides/edit.html", {
        "form": form, "video": GuideVideo.objects.filter(pk=pk).first() if pk else None,
        "switches": [{"f": form["for_job"]}, {"f": form["active"]}]})


@require("guide_settings.edit")
@require_POST
def guide_delete(request, pk):
    get_object_or_404(GuideVideo, pk=pk).delete()   # the file goes with it; a copy stays in «المحذوفات»
    undo.deleted(request, "اتمسح الفيديو.")
    return redirect("guide_settings")
