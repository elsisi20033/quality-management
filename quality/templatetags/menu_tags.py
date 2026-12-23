"""{% main_menu back as menu %}: the main menu's links for the person signed in (main_menu.py)."""
from django import template

from ..main_menu import menu

register = template.Library()


@register.simple_tag(takes_context=True)
def main_menu(context, back=None):
    """`back`: set on a page opened from «الإعدادات» (hub_tags.settings_back), so «الإعدادات» lights up."""
    request = context["request"]
    match = request.resolver_match
    return menu(context, request.user, match.url_name if match else "", in_settings=bool(back))
