"""For the templates of «لاست المنتجات» and «توقف العمل» (quality/stockouts/, quality/stoppages/) and their bars on top of
every page."""
from django import template
from django.utils import timezone

from ..stockouts import bar_rows, clock, duration
from ..stockouts.common import settings
from ..stoppages.bar import refresh_seconds, stopped_rows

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


@register.simple_tag
def stoppages_now(request):
    """What the bar of «توقف العمل» shows this person, or None."""
    return stopped_rows(request)


@register.simple_tag
def stoppage_refresh():
    """Every how many seconds an open page asks for that bar again (0: it is switched off)."""
    return refresh_seconds()


@register.filter
def out_for(out, now=None):
    """How long this product was out, in words."""
    return duration(out.seconds(now or timezone.now()))


@register.filter
def person(user):
    """The person's name, or «-» when their account was deleted."""
    return (user.get_full_name() or user.username) if user else "-"
