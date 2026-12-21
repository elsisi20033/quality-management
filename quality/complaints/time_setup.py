"""«إعدادات الشكاوى › تحليل الوقت»: saving how the complaints dashboard cuts the day and the period (by_time.py)."""
from django.contrib import messages
from django.core.exceptions import ValidationError

from ..models import ComplaintTimeSettings

FIELDS = ("day_start", "band_hours", "daily_up_to")


def save(request):
    """Save the settings sent; ValueError (shown to the person) when one of them is not allowed."""
    s = ComplaintTimeSettings.get()
    s.basis = request.POST.get("basis", "")
    for field in FIELDS:
        value = request.POST.get(field, "")
        if not value.isdigit():
            raise ValueError("كل الخانات لازم تكون أرقام صحيحة.")
        setattr(s, field, int(value))
    try:
        s.full_clean()
    except ValidationError as e:
        raise ValueError(" ".join(e.messages)) from e
    s.save()
    messages.success(request, "اتحفظت إعدادات تحليل الوقت.")
