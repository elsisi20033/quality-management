"""«التقرير الشهري للفرع»: one PDF per branch for each month, made on its own on the chosen day and time for the
month that ended, kept in an archive and sent (as a notification with its link) to the branch's own managers and to
the chosen management jobs.

Each branch's PDF has, for every report seen by branch: the reports of the month, their average and the change from
the month before, the score of each section; the recurring violations (an item that was a problem in 2+ reports of
the month, or in the month before and again this month); and, at the end, the corrective actions still open for
the branch now (whatever month their report is from). Only approved reports count, as in the weekly report."""
import datetime
import logging
import threading
from collections import OrderedDict

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.core.files.base import ContentFile
from django.db import IntegrityError, close_old_connections, transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

from . import pdf
from . import alerts
from .dashboard import _avg, _q, grade, load_visits
from .labels import auto_short
from .models import (Branch, Evaluation, Item, MonthlyReport, MonthlySettings, Notification, ReminderSent,
                     report_types)
from .brand import brand_logo
from .permissions import allowed_branches, can, chain_kinds, role_of, roles

log = logging.getLogger(__name__)
AR_MONTHS = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
             "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]
CAPA_OPEN = OrderedDict([("capa", "بانتظار الإجراء التصحيحي"), ("capa_returned", "الإجراء مرجّع للتعديل"),
                         ("capa_ops", "الإجراء بانتظار التشغيل"), ("capa_review", "الإجراء بانتظار المراجعة")])


def month_label(month):
    return f"{AR_MONTHS[month.month - 1]} {month.year}"


def first_of(day):
    return day.replace(day=1)


def next_month(month):
    return datetime.date(month.year + (month.month == 12), month.month % 12 + 1, 1)


def prev_month(month):
    return first_of(month - datetime.timedelta(days=1))


# ---------- who ----------

def is_manager(user, ms=None):
    """Sees every branch's monthly report: may change the settings, or one of the jobs that get them all."""
    ms = ms or MonthlySettings.get()
    return can(user, "digest.edit") or role_of(user) in (ms.roles or [])


def branches_for(user, ms=None):
    """The branches whose monthly report this user may open (a queryset), or None for none."""
    ms = ms or MonthlySettings.get()
    if is_manager(user, ms):
        return Branch.objects.all()
    if role_of(user) in (ms.branch_roles or []):
        return allowed_branches(user)
    return None


def may_see(user, ms=None):
    return branches_for(user, ms) is not None


def branch_people(branch, ms):
    """Active people in the branch jobs who have this branch as one of their own."""
    wanted = set(ms.branch_roles or [])
    out = []
    for u in get_user_model().objects.filter(is_active=True, profile__role__in=wanted).select_related("profile"):
        if allowed_branches(u).filter(pk=branch.pk).exists():
            out.append(u)
    return out


def managers(ms):
    wanted = set(ms.roles or [])
    return [u for u in get_user_model().objects.filter(is_active=True).select_related("profile")
            if role_of(u) in wanted]


# ---------- the report ----------

def _section(t, branch, start, end, today):
    visits = load_visits([branch.pk], start, end, t.key, hide=True)
    prev_start = prev_month(start)
    prev = load_visits([branch.pk], prev_start, start - datetime.timedelta(days=1), t.key, hide=True)
    avg, prev_avg = _avg([v["pct"] for v in visits]), _avg([v["pct"] for v in prev])

    item_ids = {l["item_id"] for v in visits for l in v["lines"] if l["item_id"]}
    labels = dict(Item.objects.filter(pk__in=item_ids).values_list("pk", "short_name"))

    def label(line):
        return labels.get(line["item_id"]) or auto_short(line["name"])

    # the reports of the month
    evs = {e.pk: e for e in Evaluation.objects.filter(pk__in=[v["id"] for v in visits])
           .select_related("created_by")}
    reports = []
    for v in visits:
        e = evs.get(v["id"])
        reports.append({"date": v["date"], "pct": v["pct"], "grade": grade(v["pct"]),
                        "problems": sum(1 for l in v["lines"] if l["problem"]),
                        "by": (e.created_by.first_name or e.created_by.username) if e and e.created_by else "",
                        "night": bool(e and e.night)})

    # section scores
    sections = OrderedDict()
    for v in visits:
        for l in v["lines"]:
            s = sections.setdefault(l["section"], [0, 0])
            s[0] += l["score"]
            s[1] += l["max"]
    section_rows = sorted(({"name": n, "pct": _q(s / m * 100), "grade": grade(_q(s / m * 100))}
                           for n, (s, m) in sections.items() if m), key=lambda r: r["pct"])

    # violations: each item's problem flags over the month's reports (oldest first)
    before = set()
    for v in prev:
        before.update(l["key"] for l in v["lines"] if l["problem"])
    trails = OrderedDict()
    for i, v in enumerate(visits):
        for l in v["lines"]:
            tr = trails.setdefault(l["key"], {"line": l, "flags": [None] * len(visits)})
            tr["flags"][i] = l["problem"]
    recurring, once = [], []
    for key, tr in trails.items():
        rated = [f for f in tr["flags"] if f is not None]
        times = sum(1 for f in rated if f)
        if not times:
            continue
        row = {"label": label(tr["line"]), "full": tr["line"]["name"], "section": tr["line"]["section"],
               "times": times, "seen": len(rated), "before": key in before, "still": bool(rated[-1]),
               "flags": tr["flags"]}
        if times >= 2 or key in before:
            recurring.append(row)
        else:
            once.append(row)
    recurring.sort(key=lambda r: (-r["times"], not r["still"], not r["before"], r["label"]))
    once.sort(key=lambda r: (not r["still"], r["label"]))

    return {"t": t, "n": len(visits), "avg": avg, "grade": grade(avg), "prev_avg": prev_avg, "prev_n": len(prev),
            "delta": (avg - prev_avg) if avg is not None and prev_avg is not None else None,
            "reports": reports, "sections": section_rows, "recurring": recurring, "once": once,
            "problems": sum(r["problems"] for r in reports)}


def _capa(branch, now):
    """The branch's corrective actions still open now, one row per problem, grouped by report."""
    groups = []
    qs = (Evaluation.objects.filter(branch=branch, status__in=list(CAPA_OPEN))
          .exclude(kind__in=chain_kinds())   # visits seen by person aren't for everyone who reads this file
          .order_by("date", "pk").prefetch_related("lines__action"))
    types = report_types()
    for e in qs:
        rows = []
        for l in e.lines.all():
            if not l.problem:
                continue
            a = getattr(l, "action", None)
            if a is not None and a.superseded:   # settled by a newer visit: not open any more
                continue
            if a is not None and a.review == "rejected":
                state, tone = "مرفوض – محتاج تعديل", "bad"
            elif a is not None and e.status == "capa_ops":
                state, tone = "مستني اعتماد التشغيل", "mid"
            elif a is not None and e.status == "capa_review":
                state, tone = "مستني المراجعة", "mid"
            elif a is not None and not a.missing():
                state, tone = "اتكتب ولسه متبعتش", "mid"
            else:
                state, tone = "لسه متكتبش", "bad"
            rows.append({"label": auto_short(l.item_name), "full": l.item_name, "section": l.section,
                         "state": state, "tone": tone, "owner": a.owner if a else "", "due": a.due if a else None,
                         "late_due": bool(a and a.due and a.due < now.date())})
        t = types.get(e.kind)
        groups.append({"e": e, "type": t.name if t else e.kind, "status": CAPA_OPEN.get(e.status, e.status),
                       "late": bool(e.deadline and e.deadline < now), "deadline": e.deadline,
                       "days": (now.date() - e.date).days, "rows": rows})
    return groups


def build(branch, month, now=None):
    now = timezone.localtime(now or timezone.now())
    start = first_of(month)
    end = next_month(start) - datetime.timedelta(days=1)
    today = min(now.date(), end)
    sections = [_section(t, branch, start, end, today) for t in report_types().values() if not t.by_chain]
    capa = _capa(branch, now)
    from .monthly_summary import approved_text   # «ملخص الشهر» written by Claude (imported here: it imports this file)
    return {"ai_summary": approved_text(branch, start), "branch": branch, "start": start, "end": end, "month_label": month_label(start),
            "sections": sections, "with_reports": [s for s in sections if s["n"]],
            "total_reports": sum(s["n"] for s in sections),
            "capa": capa, "capa_count": sum(len(g["rows"]) for g in capa),
            "recurring_count": sum(len(s["recurring"]) for s in sections), "generated_at": now}


def render_pdf(branch, month, by=None, now=None):
    data = build(branch, month, now)
    title = f"التقرير الشهري — {branch.name}"
    html = render_to_string("quality/monthly_pdf.html", {
        **data, "report_title": title, "scope": data["month_label"],
        "generated_by": (by.first_name or by.username) if by else "النظام (تلقائي)", **brand_logo()})
    base = getattr(settings, "BASE_DIR", ".")
    return pdf.make(html, str(base)), data


def make_one(branch, month, by=None, now=None):
    """Make (or make again) one branch's report for `month`. Returns (report, data)."""
    pdf, data = render_pdf(branch, month, by, now)
    summary = {"reports": {s["t"].key: {"icon": s["t"].icon, "n": s["n"], "avg": str(s["avg"] or "")}
                           for s in data["with_reports"]},
               "recurring": data["recurring_count"], "capa": data["capa_count"]}
    month = first_of(month)
    rep = MonthlyReport.objects.filter(branch=branch, month=month).first() or MonthlyReport(branch=branch,
                                                                                         month=month)
    if rep.pdf:
        rep.pdf.delete(save=False)
    rep.created_at, rep.created_by, rep.summary = timezone.now(), by, summary
    rep.pdf.save(f"monthly-{branch.pk}-{month:%Y%m}.pdf", ContentFile(pdf), save=True)
    return rep


def make(month, by=None, notify=True, now=None, branches=None):
    """Every active branch's report for `month` (or only `branches`), then tell their readers: each branch's own
    people get their branch's PDF, the management jobs one notification with the archive's link."""
    ms = MonthlySettings.get()
    month = first_of(month)
    branches = list(branches if branches is not None else Branch.objects.filter(active=True))
    made = [make_one(b, month, by, now) for b in branches]
    if notify and made:
        label = month_label(month)
        out, told = [], set()
        for rep in made:
            text = alerts.text("monthly.branch", الفرع=rep.branch.name, الشهر=label)
            for u in branch_people(rep.branch, ms) if text else []:
                out.append(Notification(user=u, url=reverse("monthly_file", args=[rep.pk]), text=text[:300]))
                told.add(u.pk)
        url = reverse("monthly") + f"?month={month:%Y-%m}"
        what = f"فرع {made[0].branch.name}" if len(made) == 1 else f"{len(made)} فرع"
        text = alerts.text("monthly.all", الشهر=label, الفروع=what)
        for u in managers(ms) if text else []:
            if u.pk not in told:
                out.append(Notification(user=u, url=url, text=text[:300]))
        Notification.objects.bulk_create(out)
    return made


def due_month(ms, now):
    """The month to report on if its time came (the month before the current one), else None."""
    now = timezone.localtime(now)
    this = first_of(now.date())
    day = this.replace(day=min(max(ms.day or 1, 1), 28))
    if now < timezone.make_aware(datetime.datetime.combine(day, ms.send_time)):
        return None
    return prev_month(this)


_running = threading.Lock()


def send_soon(now=None, background=True):
    """On schedule: make last month's reports once (in a thread, so nobody's page waits for the PDFs)."""
    if not getattr(settings, "REMINDERS_ENABLED", True):
        return None
    ms = MonthlySettings.get()   # on by default: the 1st at 09:00
    if not ms.enabled:
        return None
    month = due_month(ms, now or timezone.now())
    if month is None or MonthlyReport.objects.filter(month=month).exists():
        return None
    key = f"monthly:{month.isoformat()}"
    try:
        with transaction.atomic():
            ReminderSent.objects.create(key=key)
    except IntegrityError:   # made (or being made) already
        return None
    if not background:
        return make(month)
    if not _running.acquire(blocking=False):
        return None

    def run():
        try:
            make(month)
        except Exception:
            log.exception("monthly reports for %s failed", month)
            ReminderSent.objects.filter(key=key).delete()   # try again next minute
        finally:
            _running.release()
            close_old_connections()
    threading.Thread(target=run, daemon=True).start()
    return None


# ---------- pages ----------

def _months(today, n=12):
    out, m = [], first_of(today)
    for _ in range(n):
        out.append(m)
        m = prev_month(m)
    return out


def monthly(request):
    ms = MonthlySettings.get()
    scope = branches_for(request.user, ms)
    if scope is None:
        raise PermissionDenied
    manage = can(request.user, "digest.edit")
    today = timezone.localdate()
    last = prev_month(first_of(today))
    if request.method == "POST":
        if not manage:
            raise PermissionDenied
        if request.POST.get("kind") == "make":
            try:
                month = first_of(datetime.date.fromisoformat(request.POST.get("month", "") + "-01"))
            except ValueError:
                month = last
            month = min(month, first_of(today))
            pick = request.POST.get("branch", "")
            branches = Branch.objects.filter(pk=pick) if pick.isdigit() else None
            made = make(month, by=request.user, branches=branches)
            messages.success(request, f"اتعمل {len(made)} تقرير عن {month_label(month)} واتبعتوا للي بيستلموهم.")
            if len(made) == 1:
                return redirect(reverse("monthly_file", args=[made[0].pk]))
            return redirect(reverse("monthly") + f"?month={month:%Y-%m}")
        _save(request, ms)
        return redirect("monthly")
    rows = MonthlyReport.objects.filter(branch__in=scope).select_related("branch", "created_by")
    month = None
    try:
        month = first_of(datetime.date.fromisoformat((request.GET.get("month") or "") + "-01"))
    except ValueError:
        pass
    archive = OrderedDict()
    for r in rows[:600]:
        if month and r.month != month:
            continue
        archive.setdefault(r.month, []).append(r)
    return render(request, "quality/monthly.html", {
        "ms": ms, "manage": manage, "archive": [(m, month_label(m), rs) for m, rs in archive.items()],
        "month": month, "months": [(m, month_label(m)) for m in _months(today)], "last": last,
        "branches": Branch.objects.filter(active=True), "jobs": [(c, r.name) for c, r in roles().items()],
        "days": range(1, 29), "next_month": due_month(ms, timezone.now()),
    })


def _save(request, ms):
    post = request.POST
    ms.enabled = bool(post.get("enabled"))
    ms.day = int(post["day"]) if post.get("day", "").isdigit() and 1 <= int(post["day"]) <= 28 else 1
    try:
        ms.send_time = datetime.time.fromisoformat(post.get("send_time") or "09:00")
    except ValueError:
        ms.send_time = datetime.time(9, 0)
    ms.roles = [c for c in post.getlist("roles") if c in roles()]
    ms.branch_roles = [c for c in post.getlist("branch_roles") if c in roles()]
    if post.get("summary_mode") in dict(MonthlySettings.SUMMARY_MODES):
        ms.summary_mode = post["summary_mode"]
    if "summary_hint" in post:
        ms.summary_hint = post["summary_hint"].strip()[:2000]
    ms.save()
    messages.success(request, "اتحفظت إعدادات التقرير الشهري.")


def monthly_file(request, pk):
    rep = get_object_or_404(MonthlyReport.objects.select_related("branch"), pk=pk)
    scope = branches_for(request.user)
    if scope is None or not scope.filter(pk=rep.branch_id).exists():
        raise PermissionDenied
    try:
        f = rep.pdf.open("rb")
    except (FileNotFoundError, ValueError):
        raise Http404
    resp = FileResponse(f, content_type="application/pdf")
    resp["Content-Disposition"] = f'inline; filename="monthly-{rep.branch_id}-{rep.month:%Y%m}.pdf"'
    return resp
