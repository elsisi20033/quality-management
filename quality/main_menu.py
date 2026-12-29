"""The main menu (at the top on a wide screen, at the bottom on a phone): its links, who sees each one and their order.

The company's order is a setting («الإعدادات › ترتيب القايمة الرئيسية»: GeneralSettings.menu_order). Each person may
have an order of their own (Profile.menu_order, main_menu_page.py) unless GeneralSettings.menu_own is off. On a phone
the first GeneralSettings.menu_phone links show and the rest open from «المزيد».

A new link: a line in LINKS and in `_all_links`, and its icon in templates/quality/menu/_icons.html."""
from django.urls import reverse

from .general import current
from .order_list import put_in_shape

# (key, name on the settings page), in the starting order
LINKS = [
    ("entry", "تسجيل جديد"),
    ("dashboard", "اللوحة"),
    ("complaints", "الشكاوى"),
    ("list", "التقييمات"),
    ("approvals", "الاعتماد"),
    ("claims", "البلاغات"),
    ("bakery", "العيش"),
    ("stockouts", "لاست المنتجات"),
    ("stoppages", "التوقف"),
    ("suppliers", "الموردين"),
    ("legal", "الشئون القانونية"),
    ("settings", "الإعدادات"),
]
COMPLAINT_PAGES = ("complaints", "complaint_detail", "complaint_edit")

# this many links or more: tighter on a tablet (pages.css)
MANY = 7


def default_order():
    """The starting order: the list above."""
    return [key for key, _ in LINKS]


def _all_links(ctx):
    """{key: (may this person see it, the pages that light it up)}. `ctx`: the flags of permissions/context.py."""
    perm = ctx["perm"]
    # someone without a link for complaints finds them in a tab of «التقييمات»
    list_pages = ("list", "detail") + (() if ctx["complaints_link"] else COMPLAINT_PAGES)
    return {
        "entry": (ctx["new_entry"], ("entry", "complaint_new")),
        "dashboard": (True, ("dashboard", "complaint_dashboard")),
        "complaints": (ctx["complaints_link"], COMPLAINT_PAGES),
        "list": (perm["reports"], list_pages),
        "approvals": (perm["approvals"]["view"] or perm["dept_items"]["view"] or perm["claim"]["approve"], ("approvals", "capa")),
        "claims": (ctx["claims_link"], ("claims", "claim_new", "claim_detail", "claim_batch", "maint")),
        "bakery": (ctx["bakery_link"], ("bakery", "bakery_make", "bakery_schedule")),
        "stockouts": (perm["stockout"]["view"], ("stockouts",)),
        "stoppages": (perm["stoppage"]["view"] or perm["stoppage_centre"]["view"], ("stoppages", "stoppage_edit")),
        "suppliers": (perm["supplier"]["view"], ("suppliers", "supplier_new", "supplier_detail", "supplier_edit")),
        "legal": (perm["legal"]["view"] or perm["legal"]["edit"], ("legal", "legal_new", "legal_detail", "legal_edit")),
        "settings": (perm["settings"], ("settings",)),
    }


def own_order(user):
    """This person's own order, or [] when they have none or the company's order is for everyone."""
    profile = getattr(user, "profile", None)
    return (profile.menu_order or []) if profile and current().menu_own else []


def links(ctx, user, page=""):
    """The links this person sees, in order: {"key", "label", "url", "title", "on"}. `page`: the open page's URL name."""
    company = put_in_shape(current().menu_order, default_order())
    names, allowed = dict(LINKS), _all_links(ctx)
    out = []
    # a link missing from the person's own order (they got it later) comes after theirs, in the company's order
    for key in put_in_shape(own_order(user), company):
        may_see, pages = allowed[key]
        if not may_see:
            continue
        link = {"key": key, "label": names[key], "title": "", "on": page in pages}
        if key == "entry":   # named after what this person makes («زيارة جديدة» …)
            link.update(ctx["new_entry"])
        else:
            link["url"] = reverse(key)
        out.append(link)
    return out


def on_phone(count):
    """How many of `count` links show at the bottom of a phone. One link alone isn't put in «المزيد»: it would take
    the same room."""
    shown = current().menu_phone
    return count if not shown or count <= shown + 1 else shown


def menu(ctx, user, page="", in_settings=False):
    """What the menu's template needs: the first links, the rest (in «المزيد» on a phone) and how to draw them."""
    found = links(ctx, user, page)
    for link in found:
        if link["key"] == "settings" and in_settings:   # any page opened from «الإعدادات»
            link["on"] = True
    shown = on_phone(len(found))
    rest = found[shown:]
    return {"first": found[:shown], "rest": rest, "rest_on": any(link["on"] for link in rest),
            "many": len(found) >= MANY, "own": bool(own_order(user))}
