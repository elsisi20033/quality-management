"""What every template gets: `perm` (perm.<part>.<action>), the menu flags, and the app's name and logo."""
from django.contrib.auth.models import AnonymousUser
from django.utils.functional import SimpleLazyObject

from .. import account_menu, brand
from .caps import AREAS, EXTRAS, REPORT_ACTIONS, _report_keys, report_cap
from .pages import landing
from .roles import can, can_mcp, caps_of, descendants, role_name, role_of
from .scope import kinds_seen, own_branches, report_choices, sees_team_map, sees_visits

# besides branches / items / report types, the parts that have a card in «الإعدادات»
SETTINGS_AREAS = ("supplier_data", "complaint_data", "approval_settings", "targets", "users", "jobs", "substitutes",
                  "api", "trash", "server", "syslog", "general")


class _Perm(dict):
    """Template helper: perm.<area>.<action> (e.g. perm.branches.edit), perm.report.<key>.<action>, perm.view_all,
    and a few short names: perm.setup (branches / items / report types), perm.settings (any settings page),
    perm.people (users or jobs)."""


def perm_map(user):
    caps = caps_of(user) if user.is_authenticated else set()
    out = _Perm({c: c in caps for c, _, _ in EXTRAS})
    for code, _, _, acts in AREAS:
        out[code] = {a: f"{code}.{a}" in caps for a in acts}
    out["report"] = {k: {a: report_cap(k, a) in caps for a in REPORT_ACTIONS} for k in _report_keys()}
    out["setup"] = any(out[a]["view"] for a in ("branches", "items", "rtypes"))
    # «الإعدادات»: any of the settings pages
    # connecting Claude (MCP) is a tick on the user's page, not a matrix box; its page is in «الإعدادات» too
    out["mcp"] = bool(user.is_authenticated and can_mcp(user))
    out["settings"] = (out["setup"] or any(out[a]["view"] for a in SETTINGS_AREAS) or out["digest"]["edit"]
                       or out["early"]["edit"] or out["claim_settings"]["edit"] or out["stockout_settings"]["edit"]
                       or out["legal_data"]["edit"] or out["bakery_settings"]["edit"] or out["mcp"])
    out["people"] = out["users"]["view"] or out["jobs"]["view"]
    out["fills"] = bool(user.is_authenticated and report_choices(user))
    out["approve"] = any(v["approve"] for v in out["report"].values())
    out["capa"] = any(v["capa"] for v in out["report"].values())
    out["delete_any"] = any(v["delete"] for v in out["report"].values())
    out["reports"] = any(v["view"] for v in out["report"].values())
    return out


def context(request):
    """Template context: perm (see perm_map), role label, menu flags."""
    # an address refused before the sign-in is read (the hidden /admin/) still shows the 404 page: nobody's menu
    user = getattr(request, "user", None) or AnonymousUser()
    role = role_of(user)
    ctx = {
        "perm": perm_map(user),
        "sees_visits": sees_visits(user) if user.is_authenticated else False,
        # the «+» link in the menu: named after what this person makes (several kinds: «تسجيل جديد»)
        "new_entry": new_entry(user),
        "unread": user.notifications.filter(read=False).count() if user.is_authenticated else 0,
        "role_label": role_name(role) if role else "",
        # managers (a job with jobs under it) get «فريقي»
        "has_team": bool(role and descendants(role) and can(user, "team.view")),
        "team_map": sees_team_map(user) if user.is_authenticated else False,
        "sees_plan": bool(role and can(user, "plan.view")),
        "sees_digests": _sees_digests(user),
        "sees_monthly": _sees_monthly(user),
        "can_mcp": can_mcp(user) if user.is_authenticated else False,
        "must_change": bool(getattr(getattr(user, "profile", None), "must_change_password", False)),
        # «مطلوب منك النهارده»: corrective actions this person has to write (worked out only if a page shows it)
        "capa_todo": SimpleLazyObject(lambda: _capa_todo(user)),
        # branches whose empty form the phone keeps for offline use (only for people who fill reports in)
        "offline_forms": ",".join(str(pk) for pk in own_branches(user).filter(active=True).values_list("pk", flat=True))
        if user.is_authenticated and report_choices(user) else "",
        # those reports, in tab order, and how many pages a minute the phone may ask for by itself (auto_use.py)
        "offline_reports": ",".join(report_choices(user)) if user.is_authenticated else "",
        "offline_pages_min": _pages_min(),
        # the page is being copied for the phone, to open later with no connection (offline_visits.py)
        "offline_copy": _is_copy(request),
        # the phone is asking for the page before the tap (live/ahead.py)
        "page_ahead": _is_ahead(request),
        # «الإعدادات العامة» (grades, photos …) for the pages that show them
        "general": SimpleLazyObject(_general),
        # the app's name, color and logo (quality/brand.py)
        **brand.context(),
        # which of these have a link in the main menu (main_menu.py)
        "complaints_link": _complaints_link(user),
        "claims_link": _claims_link(user),
        # whoever orders bread or makes it. A system admin, who has every link already, finds it in the menu under their name
        "bakery_link": role != "admin" and (can(user, "bread_order.edit") or can(user, "bread_make.view")),
        # whoever reports what ran out; who only reads it, or sets it up, finds it in the menu under their name
        "stockouts_link": can(user, "stockout.edit") and not can(user, "stockout_settings.edit"),
    }
    # the menu under the person's name (account_menu.py), worked out only if a page shows it
    ctx["menu_groups"] = SimpleLazyObject(lambda: account_menu.groups(ctx))
    ctx["menu_branch"] = SimpleLazyObject(lambda: account_menu.only_branch(user))
    return ctx


def _complaints_link(user):
    """Whether «الشكاوى» has its own link in the main menu: for people who see complaints and no reports, and for
    people whose work is complaints: the page they open on (theirs or their job's, «يفتح على») is «شكاوى العملاء».
    The others reach complaints from the tab in «التقييمات»."""
    if not (can(user, "complaint.view") or can(user, "complaint.edit")):
        return False
    return not kinds_seen(user) or landing(user) == "complaints"


def _claims_link(user):
    """Whether «البلاغات» has its own link in the main menu: for whoever does something there (opens a claim, approves,
    answers, or decides who it counts on). Someone who only reads them finds it in the menu under their name."""
    return can(user, "claim.view") and any(can(user, cap) 
                                             for cap in ("claim.edit", "claim.approve", "claim_work.edit", "claim_charge.edit"))


def _is_copy(request):
    from ..offline_visits import is_copy
    return is_copy(request)


def _is_ahead(request):
    from ..live import is_ahead
    return is_ahead(request)


def _pages_min():
    from ..security import current
    return current().hidden_pages_min


def _general():
    from ..general import current
    return current()


def _capa_todo(user):
    from ..workflow import capa_todo
    return capa_todo(user)


def _sees_digests(user):
    if not user.is_authenticated or role_of(user) is None:
        return False
    if can(user, "digest.view"):
        return True
    from ..models import DigestSettings
    ds = DigestSettings.objects.order_by("pk").first()
    return bool(ds and role_of(user) in (ds.roles or []))


def _sees_monthly(user):
    if not user.is_authenticated or role_of(user) is None:
        return False
    if can(user, "digest.edit"):
        return True
    from ..models import MonthlySettings
    ms = MonthlySettings.objects.order_by("pk").first() or MonthlySettings()   # not saved yet: the defaults
    return role_of(user) in set(ms.roles or []) | set(ms.branch_roles or [])


def _new_report(user):
    if not user.is_authenticated:
        return None
    from ..models import rtype
    choices = report_choices(user)
    return rtype(choices[0]) if choices else None


# the menu link's name when a person makes only one kind of thing (any other report: its own name)
ONE_KIND = {"quality": "تقييم جديد", "maintenance": "تقرير صيانة جديد", "visit": "زيارة جديدة",
            "complaints": "شكوى جديدة"}


def new_entry(user):
    """The «+» link in the menu: {"url", "label", "title"}, or None for someone who makes nothing. Named after the
    one thing this person makes (a quality visit, a checklist, a complaint …); someone who makes several kinds gets
    «تسجيل جديد», which opens the «new» page with a tab for each of them."""
    if not user.is_authenticated:
        return None
    from django.urls import reverse

    from ..models import rtype
    kinds = [rtype(k) for k in report_choices(user)]
    names = [t.name for t in kinds]
    if can(user, "complaint.edit"):
        names.append("الشكاوى")
    if not names:
        return None
    if len(names) > 1:
        return {"url": reverse("entry"), "label": "تسجيل جديد", "title": "، ".join(names)}
    if not kinds:   # complaints only (the call centre)
        return {"url": reverse("complaint_new"), "label": ONE_KIND["complaints"], "title": names[0]}
    t = kinds[0]
    return {"url": reverse("entry") + ("" if t.key == "quality" else f"?report={t.key}"),
            "label": ONE_KIND.get(t.key, t.name), "title": t.name}
