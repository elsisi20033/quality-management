"""The «💬 الشكاوى» tab, next to the report tabs (quality, maintenance …) on three pages, as if complaints were one
more report:

- the dashboard (اللوحة) → the complaints dashboard (dashboard_page.py)
- the reports list (التقييمات والتقارير) → the complaints list (list_page.py)
- the «new report» page (تقييم جديد) → the complaint form (form_page.py)

On the complaint pages the same tabs are shown, with the report tabs pointing back to their page (`tabs_url`).
The tabs themselves are drawn by the template `_report_tabs.html`."""
from django.urls import reverse

from ..models import report_types
from ..permissions import branch_kinds_seen, report_choices, sees_report

# page → (the reports page it sits beside, the complaints page of its tab)
PAGES = {"dashboard": ("dashboard", "complaint_dashboard"), "list": ("list", "complaints"),
         "entry": ("entry", "complaint_new")}


def report_tabs(user, page):
    """The report tabs this person sees on `page` ('dashboard', 'list' or 'entry'), as on the reports page itself."""
    types = report_types()
    if page == "dashboard":   # the dashboard is by branch: reports seen by person (branch visits) aren't on it
        kinds = branch_kinds_seen(user)
        return [t for t in types.values() if not t.by_chain and t.key in kinds]
    if page == "list":
        return [t for t in types.values() if sees_report(user, t)]
    return [types[k] for k in report_choices(user)]


def tabs_context(user, page):
    """What `_report_tabs.html` needs on a complaint page: the report tabs (pointing at their page) and ours, on."""
    reports_page, ours = PAGES[page]
    return {"tab_types": report_tabs(user, page), "tabs_url": reverse(reports_page), "cmp_tab": reverse(ours),
            "report": "complaints"}


# who may open the complaints tab of each page
PAGE_CAPS = {"dashboard": ("complaint.view",), "list": ("complaint.view", "complaint.edit"),
             "entry": ("complaint.edit",)}


def complaints_instead(request, page):
    """On a reports page: go to its complaints tab when it is asked for (?report=complaints), or when this person
    sees no report there but works on complaints (the call centre). None = stay on the page."""
    from django.shortcuts import redirect

    from ..permissions import can
    if request.method != "GET" or not any(can(request.user, cap) for cap in PAGE_CAPS[page]):
        return None
    if request.GET.get("report") == "complaints" or not report_tabs(request.user, page):
        return redirect(PAGES[page][1])
    return None
