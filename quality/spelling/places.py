"""The fields the correction can work in. A new field: add it here, and its tag in the page's template."""
from ..models import SpellingSettings
from ..page_memo import once
from ..permissions import can, report_choices


def _writes_visits(user):
    return "quality" in report_choices(user)


def _writes_complaints(user):
    return can(user, "complaint.edit")


# place: (its name on the settings page, who writes in it)
PLACES = {
    "quality_notes": ("تقييم الجودة: ملاحظات البنود والملاحظات العامة", _writes_visits),
    "complaint_details": ("الشكاوى: تفاصيل الشكوى", _writes_complaints),
    # off at first: the customer's address is often written here
    "complaint_notes": ("الشكاوى: الملاحظات الإضافية (ممكن يبقى فيها عنوان العميل)", _writes_complaints),
}


def settings_now():
    """The settings, read once per page."""
    return once("spelling", SpellingSettings.get)


def active(place, user):
    """Whether what `user` types in `place` is corrected: switched on, chosen, allowed, and there is a key."""
    s = settings_now()
    return bool(place in PLACES and s.enabled and place in s.places and (s.gemini_key or s.groq_key)
                and PLACES[place][1](user))


def first_typed(saved, before, after):
    """What a person wrote before the correction, to keep beside the field: `before` came with the form, `after` is the
    text being saved. The `saved` one stays when the record is edited and corrected again; an emptied field keeps none."""
    before = (before or "").strip()
    if not after:
        return ""
    return saved or (before if before != after else "")


def keep_typed(typed, field, before, after):
    """`first_typed` for a record that keeps its fields' texts together: `typed` is {field: text}."""
    rest = {name: text for name, text in typed.items() if name != field}
    kept = first_typed(typed.get(field, ""), before, after)
    return {**rest, field: kept} if kept else rest
