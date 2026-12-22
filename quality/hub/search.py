"""What the search box of «الإعدادات» finds: every page this person may open, and each setting inside the general
settings and the approval settings. The list is sent with the page and filtered there (settings.js)."""
from django.urls import reverse


def _general_entries():
    from ..general_page import SECTIONS, GeneralForm
    fields = GeneralForm().fields
    here = reverse("general_settings")
    return [{"title": fields[name].label, "where": title, "url": f"{here}?s={key}#id_{name}", "words": ""}
            for key, _, title, basic, more in SECTIONS for name in (*basic, *more)]


def _approval_entries():
    from ..approval.settings_page import PolicyForm
    here = reverse("approval_settings")
    return [{"title": field.label, "where": "خطوات الاعتماد", "url": f"{here}#id_{name}", "words": ""}
            for name, field in PolicyForm().fields.items()]


def entries(user, groups, tools):
    """[{"title", "where", "url", "words"}]: the pages first, then the settings inside them."""
    from ..permissions import can
    out = [{"title": page["title"], "where": group["title"], "url": page["url"],
            "words": f'{page["help"]} {page["words"]}'} for group in groups for page in group["pages"]]
    out += [{"title": page["title"], "where": "السجلات والمتابعة", "url": page["url"],
             "words": f'{page["help"]} {page["words"]}'} for page in tools]
    if can(user, "approval_settings.view"):
        out += _approval_entries()
    if can(user, "general.view"):
        out += _general_entries()
    return out
