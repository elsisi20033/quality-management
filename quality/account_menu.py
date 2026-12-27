"""The menu under the person's name: their name and job, the work pages they may open (in groups), then the account's
own settings. The template is `templates/quality/account/_menu.html`.

A new work page: add a line to `_groups`, and its icon to `templates/quality/account/_icons.html`."""
from django.urls import reverse

# up to this many pages are shown as one group (how the menu is drawn, not a rule of the work)
ONE_GROUP = 4


def _page(icon, label, name, on):
    """One tile. `icon`: the icon's name in _icons.html; `name`: the page's URL name; `on`: may this person open it."""
    return {"icon": icon, "label": label, "url": reverse(name) if on else "", "on": bool(on)}


def _groups(ctx):
    """Every group with all its pages. `ctx`: the menu flags worked out in permissions/context.py."""
    perm = ctx["perm"]
    # whoever edits the weekly / monthly reports' settings opens them from «الإعدادات» instead
    reads_only = not perm["digest"]["edit"]
    return [
        ("المتابعة", [
            _page("team", "فريقي", "team", ctx["has_team"]),
            _page("map", "خريطة الفريق", "live_map", ctx["has_team"] and ctx["team_map"]),
            _page("departments", "لوحات الإدارات", "department_boards", perm["departments"]["view"]),
            _page("plan", "خطة الزيارات", "plan", ctx["sees_plan"]),
            _page("claims", "البلاغات", "claims", perm["claim"]["view"] and not ctx["claims_link"]),
            _page("bakery", "أوردرات العيش", "bakery", perm["bread_order"]["view"] and not ctx["bakery_link"]),
            _page("stockouts", "المنتجات الخلصانة", "stockouts", perm["stockout"]["view"] and not ctx["stockouts_link"]),
            _page("early", "الإنذار المبكر", "early_warnings", perm["early"]["view"]),
        ]),
        ("التحليل والتقارير", [
            _page("items", "تحليل البنود", "analysis", perm["analysis"]["view"]),
            _page("readings", "القراءات", "readings", perm["analysis"]["view"]),
            _page("builder", "صانع التقارير", "builder", perm["builder"]["view"]),
            _page("report", "التقرير الأسبوعي", "digests", ctx["sees_digests"] and reads_only),
            _page("report", "التقرير الشهري", "monthly", ctx["sees_monthly"] and reads_only),
        ]),
    ]


def groups(ctx):
    """The groups this person sees: only the pages they may open, and no empty group. Someone with a few pages gets
    them in one group."""
    found = [(title, [p for p in pages if p["on"]]) for title, pages in _groups(ctx)]
    found = [(title, pages) for title, pages in found if pages]
    everything = [p for _, pages in found for p in pages]
    if len(found) > 1 and len(everything) <= ONE_GROUP:
        found = [("المتابعة والتقارير", everything)]
    # 2 or 4 tiles look better two in a row than three
    return [{"title": title, "pages": pages, "pairs": len(pages) in (2, 4)} for title, pages in found]


def only_branch(user):
    """The branch's name for someone who works in just one («مدير فرع · طلخا»), else ""."""
    from .permissions import own_branches
    names = list(own_branches(user).filter(active=True).values_list("name", flat=True)[:2])
    return names[0] if len(names) == 1 else ""
