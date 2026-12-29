"""The page «الإعدادات» (the groups, or one group's pages with ?g=<key>), and the line that leads back to it from
every settings page."""
from django.core.exceptions import PermissionDenied
from django.shortcuts import render
from django.urls import reverse

from .attention import warnings
from .groups import visible_groups, visible_tools
from .search import entries

# settings pages that aren't a card themselves (they open from another page) → the page they belong to
OPENED_FROM = {"bakery_schedule": "bakery_settings",
               "guide_new": "guide_settings", "guide_edit": "guide_settings", "guide_watched": "guide_settings",
               "monthly_summaries": "monthly", "user_edit": "users", "user_new": "users", "user_share": "users",
               "job_edit": "org", "job_new": "org", "department_edit": "org", "department_new": "org"}

# the URL names with a card in «الإعدادات»: checked first, so the other pages of the app cost nothing
CARDS = {"setup", "general_settings", "targets", "approval_settings", "cause_types", "substitutes",
         "complaint_settings", "supplier_data", "users", "org", "alert_settings", "digests", "monthly", "early_settings", "absent_settings",
         "claim_settings", "guide_settings", "legal_settings", "stockout_settings", "stoppage_settings", "bakery_settings", "security",
         "api_docs", "trash", "syslog", "server", "errors"}


def settings_hub(request):
    from ..permissions import perm_map
    if not perm_map(request.user)["settings"]:
        raise PermissionDenied
    groups, tools = visible_groups(request.user), visible_tools(request.user)
    group = next((g for g in groups if g["key"] == request.GET.get("g")), None)
    if group is None and len(groups) == 1:   # one group only: no use in a page with one button
        group = groups[0]
    return render(request, "quality/settings/hub.html", {
        "groups": groups, "group": group, "tools": tools, "only": len(groups) == 1,
        "warnings": warnings(request.user), "entries": entries(request.user, groups, tools)})


def back_link(request):
    """{"url", "title", "page" (the name of the card that opened it)} of the group the open page belongs to (None when the page isn't a settings page, or the
    person has no settings). A page with cards in several groups goes back to the group of the card that opened it:
    the one whose «?s=…» is in the address."""
    match = request.resolver_match
    if match is None or not request.user.is_authenticated:
        return None
    name = OPENED_FROM.get(match.url_name, match.url_name)
    if name not in CARDS:
        return None
    hub = reverse("settings")
    found = [(page, group) for group in visible_groups(request.user) for page in group["pages"]
             if page["name"] == name]
    if found:
        here = request.get_full_path()
        page, group = next(((page, group) for page, group in found if page["url"] == here), found[0])
        opened = page["title"] if page["url"] == here else ""
        return {"url": f'{hub}?g={group["key"]}', "title": group["title"], "page": opened}
    is_tool = any(page["name"] == name for page in visible_tools(request.user))
    return {"url": hub, "title": "", "page": ""} if is_tool else None
