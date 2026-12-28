"""For the templates of «لاست المنتجات» (quality/stockouts/) and the bar in base.html."""
from django import template
from django.utils import timezone

from ..stockouts import bar_rows, clock, duration
from ..stockouts.common import settings

register = template.Library()
register.filter("duration", duration)
register.filter("clock", clock)


@register.simple_tag
def stockouts_now(request):
    """What the bar shows this person, or None."""
    return bar_rows(request)


@register.simple_tag
def stockout_refresh():
    """Every how many seconds an open page asks for the bar again (0: the whole thing is switched off)."""
    s = settings()
    return s.refresh_seconds if s.enabled else 0


@register.filter
def out_for(out, now=None):
    """How long this product was out, in words."""
    return duration(out.seconds(now or timezone.now()))


@register.filter
def person(user):
    """The person's name, or «-» when their account was deleted."""
    return (user.get_full_name() or user.username) if user else "-"
