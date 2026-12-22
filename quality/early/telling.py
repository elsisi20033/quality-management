"""Who hears of an early warning, and sending it: one alert per warning, or a single one when a person gets many."""
from django.urls import reverse

from .. import alerts
from ..models import Notification, rtype
from ..permissions import branch_allowed, can, report_cap


def may_see(user, w):
    """`user` may see warning `w`: «الإنذار المبكر», the branch, and the report (or the complaints) it is about."""
    part = report_cap(w.report, "view") if w.kind == "score" else "complaint.view"
    return can(user, "early.view") and can(user, part) and branch_allowed(user, w.branch)


def people(w, codes):
    """The people behind the «who» codes (alert_list.WHO, jobs and departments) who may see warning `w`, each once."""
    from ..complaints.telling import branch_people
    from ..workflow import branch_managers, followers, policy
    pol = policy(w.report or "quality")
    found = alerts.job_people(codes)   # their branches are checked below
    if "branch" in codes:
        found += branch_managers(w.branch, pol) if w.kind == "score" else branch_people(w.branch)
    if "ops" in codes or "sector" in codes:
        ops, sector = followers(w.branch, pol)
        found += (ops if "ops" in codes else []) + (sector if "sector" in codes else [])
    return [u for u in {u.pk: u for u in found}.values() if may_see(u, w)]


def _ltr(value):
    """A number kept in one piece inside Arabic text."""
    return f"\u2066{value}\u2069"


def _plain(number):
    """4.0 → 4, 1.5 → 1.5."""
    return f"{number:.1f}".removesuffix(".0")


def text_of(w):
    """The alert's text about this warning ("" when it's switched off)."""
    if w.kind == "score":
        return alerts.text("early.score", الفرع=w.branch.name, التقرير=rtype(w.report).name, العدد=_ltr(w.span),
                           كان=_ltr(f"{_plain(w.before)}%"), بقى=_ltr(f"{_plain(w.now)}%"))
    return alerts.text("early.complaints", الفرع=w.branch.name, الأيام=_ltr(w.span),
                       كان=_ltr(_plain(w.before)), بقى=_ltr(_plain(w.now)))


def tell(warnings, settings):
    """Tell about these new warnings. Someone with more than «group_over» of them gets one alert for all."""
    page = reverse("early_warnings")
    mine = {}   # person → their warnings
    for w in warnings:
        for u in people(w, alerts.who(f"early.{w.kind}")):
            mine.setdefault(u, []).append(w)
    notes = []
    for u, ws in mine.items():
        if len(ws) > settings.group_over and alerts.is_on("early.many"):
            names = list(dict.fromkeys(w.branch.name for w in ws))
            shown = "، ".join(names[:5]) + (f" و{_ltr(len(names) - 5)} غيرهم" if len(names) > 5 else "")
            texts = [(alerts.text("early.many", العدد=_ltr(len(ws)), الفروع=shown), page)]
        else:
            texts = [(text_of(w), f"{page}#w{w.pk}") for w in ws]
        notes += [Notification(user=u, text=text[:300], url=url, kind="early") for text, url in texts]
    Notification.objects.bulk_create(notes)
