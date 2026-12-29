"""For the templates that show an explainer video (quality/guides/): the card on a person's first page, the button
«شرح الصفحة دي», and a video's length."""
from django import template

from ..guides import mine
from ..guides.common import button_for, card_for, settings
from ..guides.watched import length_text
from ..permissions import landing

register = template.Library()
register.filter("minutes", length_text)


def _first_time(request):
    """The player goes in the page once, however many buttons open it."""
    if getattr(request, "guide_player", False):
        return False
    request.guide_player = True
    return True


@register.simple_tag
def has_guides(user):
    return bool(mine(user))


@register.inclusion_tag("quality/guides/_card.html", takes_context=True)
def guide_card(context):
    """The reminder, only on the page this person opens on."""
    request = context.get("request")
    user = getattr(request, "user", None)   # a «not found» page can come before the person is known (middleware.py)
    if user is None:
        return {}
    match = request.resolver_match
    if (not user.is_authenticated or context.get("must_change") or context.get("offline_copy")
            or match is None or match.url_name != landing(user)):
        return {}
    video = card_for(user)
    return {"video": video, "title": settings().card_title, "general": context.get("general"),
            "player": bool(video) and _first_time(request)}


@register.inclusion_tag("quality/guides/_button.html", takes_context=True)
def guide_button(context, place):
    """«شرح الصفحة دي», when this page has a video for this person's job. `place`: a key of guides/places.py."""
    request = context["request"]
    video = None if context.get("offline_copy") else button_for(request.user, place)
    return {"video": video, "general": context.get("general"),
            "player": bool(video) and _first_time(request)}
