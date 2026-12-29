"""The form of one stoppage: the place, from when to when, and why."""
import datetime

from django import forms
from django.db.models import Q
from django.utils import timezone

from ..models import Stoppage, StoppageReason
from .common import CENTRE, places


def this_minute():
    """Now without its seconds: all the times here are in minutes, as the form writes them."""
    return timezone.now().replace(second=0, microsecond=0)


class TimeInput(forms.DateTimeInput):
    """The phone's own box for a day and a time."""

    input_type = "datetime-local"

    def __init__(self):
        super().__init__(format="%Y-%m-%dT%H:%M", attrs={"class": "input num"})


class StoppageForm(forms.ModelForm):
    place = forms.ChoiceField(label="المكان", widget=forms.Select(attrs={"class": "input"}))

    class Meta:
        model = Stoppage
        fields = ["place", "reason", "started_at", "ended_at", "note"]
        widgets = {"started_at": TimeInput(), "ended_at": TimeInput(),
                   "reason": forms.Select(attrs={"class": "input"}),
                   "note": forms.Textarea(attrs={"class": "input", "rows": 2})}
        help_texts = {"started_at": "سيبه فاضي لو وقف دلوقتي.", "ended_at": "سيبه فاضي لو لسه واقف."}

    def __init__(self, *args, user, settings, **kwargs):
        super().__init__(*args, **kwargs)
        self.settings, one = settings, self.instance
        choices = places(user, settings.centre_name, "edit")
        if one.pk:
            now_at = str(one.branch_id or CENTRE)
            self.initial["place"] = now_at
            if now_at not in dict(choices):   # its branch isn't active any more
                choices.append((now_at, one.place))
        elif len(choices) > 1:
            choices.insert(0, ("", "اختار المكان"))
        self.fields["place"].choices = choices
        self.fields["reason"].queryset = StoppageReason.objects.filter(Q(active=True) | Q(pk=one.reason_id))
        # a reason deleted from the list since: its name stays on this stoppage
        self.fields["reason"].empty_label = one.reason_name if one.reason_name and not one.reason_id else "لسه مش معروف"
        self.fields["started_at"].required = False

    def clean_started_at(self):
        start = self.cleaned_data["started_at"] or self.instance.started_at or this_minute()
        if start > timezone.now():
            raise forms.ValidationError("الوقت ده لسه مجاش.")
        oldest = timezone.now() - datetime.timedelta(days=self.settings.back_days)
        if "started_at" in self.changed_data and start < oldest:
            raise forms.ValidationError(f"ينفع تسجل لحد {self.settings.back_days} يوم فاتوا بس.")
        return start

    def clean_ended_at(self):
        end = self.cleaned_data["ended_at"]
        if end and end > timezone.now():
            raise forms.ValidationError("الوقت ده لسه مجاش.")
        return end

    def clean(self):
        data = super().clean()
        reason, end = data.get("reason"), data.get("ended_at")
        if reason:
            self.instance.reason_name = reason.name
        elif "reason" in self.changed_data:
            self.instance.reason_name = ""
        if reason and reason.needs_note and not data.get("note"):
            self.add_error("note", f"اكتب التفاصيل: «{reason.name}» لوحده مش كفاية.")
        if end and self.settings.need_reason and not self.instance.reason_name and "reason" not in self.errors:
            self.add_error("reason", "اختار السبب علشان التوقف يتقفل.")
        if data.get("place") and data.get("started_at") and "ended_at" not in self.errors:
            self._check_times(data["place"], data["started_at"], end)
        return data

    def _check_times(self, place, start, end):
        """It ends after it starts, and no other stoppage of this place covers a part of the same time."""
        if end and end < start:
            self.add_error("ended_at", "لازم يكون بعد وقت التوقف.")
            return
        self.instance.branch_id = None if place == CENTRE else int(place)
        others = Stoppage.objects.filter(branch=self.instance.branch_id).exclude(pk=self.instance.pk)
        others = others.filter(Q(ended_at=None) | Q(ended_at__gt=start))
        if end:
            others = others.filter(started_at__lt=end)
        if others.exists():
            self.add_error(None, f"في توقف تاني متسجل لـ{self.instance.place} في نفس الوقت. عدّله بدل ما تسجل واحد جديد.")
