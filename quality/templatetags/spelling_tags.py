"""`{% spelling "place" "field id" "field name" %}`: the panel of «تصحيح الكتابة» under a field. Nothing when the
correction is off there."""
from django import template

from ..page_memo import once
from ..spelling import active
from ..spelling.places import settings_now

register = template.Library()


@register.inclusion_tag("quality/spelling/_panel.html", takes_context=True)
def spelling(context, place, field_id, name):
    request = context["request"]
    on = once(("spelling in", place, request.user.pk), lambda: active(place, request.user))   # a report has many notes
    # `typed`: what the person wrote before a correction, when the form comes back with a mistake in it
    return {"on": on, "place": place, "field_id": field_id, "name": name, "typed": request.POST.get(f"typed_{name}", ""),
            "save_wait": settings_now().save_wait if on else 0}
