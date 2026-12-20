"""{% part_alerts "workflow" %}: the alerts' cards of one part, shown inside that part's own settings page (only to
people who may see them; quality/alerts/page.py)."""
from django import template

from ..alerts import part_context

register = template.Library()


@register.inclusion_tag("quality/alerts/_part.html", takes_context=True)
def part_alerts(context, key, title=True):
    request = context["request"]
    ctx = part_context(request.user, key) or {}
    ctx.update(csrf_token=context.get("csrf_token"), next=request.get_full_path(), show_title=title)
    return ctx
