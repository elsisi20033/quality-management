"""{% settings_back as back %}: where the «← الإعدادات» line of a settings page leads (hub/page.py)."""
from django import template

from ..hub import back_link

register = template.Library()


@register.simple_tag(takes_context=True)
def settings_back(context):
    request = context.get("request")
    return back_link(request) if request else None
