"""«التقرير الأسبوعي»: a PDF for management on each week (Saturday to Friday), made on its own on the chosen day and
time for the week that ended, kept in an archive and sent (as a notification with its link) to the chosen jobs.
Per report chosen: reports, average and change from the week before, the branches ranked, branches with no report,
the items that failed most and the recurring problems, targets reached / far and problems across many branches;
then the reports not done on time, the visit plan (planned / done / missed per supervisor, and keeping to it over 4
weeks), the open approvals and the corrective actions late per branch manager. It covers every branch."""
import datetime
import logging
import threading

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

from . import alerts
from .insights import plan_compliance
from .models import (WEEK_ORDER, WEEKDAYS, Branch, DigestSettings, Evaluation, Notification, ReminderSent,
                     WeeklyDigest, report_types, week_start)
from .brand import brand_logo
from .permissions import UNAPPROVED, can, role_of, roles

log = logging.getLogger(__name__)
OPEN = {"pending": "بانتظار الاعتماد", "returned": "مرجّعة للمشرف", "capa": "بانتظار الإجراء التصحيحي",
        "capa_ops": "الإجراء بانتظار التشغيل", "capa_review": "الإجراء بانتظار المراجعة", "capa_returned": "الإجراء مرجّع"}


def kinds(ds):
    """The reports the weekly report covers: those chosen (seen by branch), or all of them."""
    types = {k: t for k, t in report_types().items() if not t.by_chain}
    chosen = [k for k in (ds.kinds or []) if k in types]
    return chosen or list(types)


def may_see(user, ds=None):
    ds = ds or DigestSettings.get()
    return can(user, "digest.view") or role_of(user) in (ds.roles or [])


def recipients(ds):
    wanted = set(ds.roles or [])
    return [u for u in get_user_model().objects.filter(is_active=True).select_related("profile")
            if role_of(u) in wanted]


def build(start, ds, now=None):
    from . import dashboard, plans, reminders
    now = timezone.localtime(now or timezone.now())
    end = start + datetime.timedelta(days=6)
    today = min(now.date(), end)
    params = {"p": "custom", "from": start.isoformat(), "to": end.isoformat()}
    sections = []
    for key in kinds(ds):
        t = report_types()[key]
        # it goes to management (the operations side too): approved reports only
        d = dashboard.build(Branch.objects.all(), {**params, "report": key}, today, hide=True)
        sections.append({"t": t, "d": d})

    due = []
    if ds.include_due:
        for t in report_types().values():
            if not t.has_due or t.key not in kinds(ds):
                continue
            days = [start] if t.weekly else [start + datetime.timedelta(days=i) for i in range(7)]
            per_branch = {}
            checked = 0
            for day in days:
                at = t.due_at(day)
                if at is None or at > now:
                    continue
                checked += 1
                for b in reminders.missing(t, day):
                    per_branch.setdefault(b, 0)
                    per_branch[b] += 1
            if checked:
                due.append({"t": t, "checked": checked, "label": t.due_label(),
                            "rows": sorted(per_branch.items(), key=lambda kv: (-kv[1], kv[0].name))})

    plan = plans.week_summary(start) if ds.include_plan else None
    if plan is not None:
        # and the last 4 weeks, to see who keeps to the plan beyond one week
        month = plan_compliance(end - datetime.timedelta(days=27), end,
                                max(now.date(), end + datetime.timedelta(days=1)))
        by_user = {r["u"].pk: r for r in month["rows"]}
        for r in plan["rows"]:
            r["month"] = by_user.get(r["u"].pk)
        plan["month"] = month

    approval = None
    if ds.include_approval:
        # the stages after approval only: what's waiting for approval or back with its supervisor isn't shown to
        # the operations side (permissions.sees_unapproved)
        qs = Evaluation.objects.filter(status__in=[s for s in OPEN if s not in UNAPPROVED], kind__in=kinds(ds))
        rows = []
        for status, label in OPEN.items():
            if status in UNAPPROVED:
                continue
            sq = qs.filter(status=status)
            n = sq.count()
            if n:
                rows.append({"label": label, "n": n, "late": sq.filter(deadline__lt=now).count()})
        approval = {"rows": rows, "total": sum(r["n"] for r in rows)}
        # corrective actions late per branch manager (last 30 days): sent late, still not sent, closed without one
        from .approval import _capa_board
        board = _capa_board(Evaluation.objects.filter(deleted_at__isnull=True, kind__in=kinds(ds)), "30")
        approval["capa_late"] = [m for m in board["managers"] if m["late"] or m["open_late"] or m["missed"]]

    departments = None
    if ds.include_departments:   # each department's reports against their targets, its complaints and people
        from .department_board import digest_rows
        departments = digest_rows(start, end)

    capa = None
    if ds.include_capa:   # each branch's answers to the corrective actions and how well they held (capa_follow.py)
        from .capa_follow import follow
        branch_ids = list(Branch.objects.filter(active=True).values_list("pk", flat=True))
        capa = []
        for k in kinds(ds):
            d = follow(branch_ids, start, end, k, now)
            if d and not d.get("empty"):
                capa.append({"t": report_types()[k], "d": d})

    return {"start": start, "end": end, "sections": sections, "due": due, "plan": plan, "approval": approval,
            "departments": departments, "capa": capa, "generated_at": now}


def render_pdf(start, ds, by=None, now=None):
    from weasyprint import HTML
    data = build(start, ds, now)
    title = "التقرير الأسبوعي للإدارة"
    html = render_to_string("quality/digest_pdf.html", {
        **data, "report_title": title, "scope": f"{start:%d/%m} – {data['end']:%d/%m/%Y}",
        "generated_by": (by.first_name or by.username) if by else "النظام (تلقائي)", **brand_logo()})
    base = getattr(settings, "BASE_DIR", ".")
    return HTML(string=html, base_url=str(base)).write_pdf(), data


def make(start, by=None, notify=True, now=None):
    """Make (or make again) the weekly report of the week starting `start` and tell its readers."""
    ds = DigestSettings.get()
    pdf, data = render_pdf(start, ds, by, now)
    summary = {"reports": {s["t"].key: {"icon": s["t"].icon, "n": s["d"]["kpi"]["visits"], "avg": str(s["d"]["kpi"]["avg"] or "")}
                           for s in data["sections"]}}
    digest = WeeklyDigest.objects.filter(week_start=start).first() or WeeklyDigest(week_start=start)
    if digest.pdf:
        digest.pdf.delete(save=False)
    digest.created_at, digest.created_by, digest.summary = timezone.now(), by, summary
    digest.pdf.save(f"weekly-{start:%Y%m%d}.pdf", ContentFile(pdf), save=True)
    if notify:
        url = reverse("digest_file", args=[digest.pk])
        text = alerts.text("weekly.ready", من=f"{start:%d/%m}", إلى=f"{data['end']:%d/%m}")
        if text:
            Notification.objects.bulk_create(Notification(user=u, text=text[:300], url=url) for u in recipients(ds))
    return digest


def due_week(ds, now):
    """The week to report on if its time came (the week before the current one), else None."""
    now = timezone.localtime(now)
    this_week = week_start(now.date())
    send_day = this_week + datetime.timedelta(days=(ds.weekday - this_week.weekday()) % 7)
    if now < timezone.make_aware(datetime.datetime.combine(send_day, ds.send_time)):
        return None
    return this_week - datetime.timedelta(days=7)


_running = threading.Lock()


def send_soon(now=None, background=True):
    """On schedule: make last week's report once (in a thread, so nobody's page waits for the PDF)."""
    if not getattr(settings, "REMINDERS_ENABLED", True):
        return None
    ds = DigestSettings.get()   # on by default (Saturday 09:00, to the system admin and the quality manager)
    if not ds.enabled:
        return None
    week = due_week(ds, now or timezone.now())
    if week is None or WeeklyDigest.objects.filter(week_start=week).exists():
        return None
    try:
        with transaction.atomic():
            ReminderSent.objects.create(key=f"digest:{week.isoformat()}")
    except IntegrityError:   # made (or being made) already
        return None
    if not background:
        return make(week)
    if not _running.acquire(blocking=False):
        return None

    def run():
        try:
            make(week)
        except Exception:
            log.exception("weekly report for %s failed", week)
            ReminderSent.objects.filter(key=f"digest:{week.isoformat()}").delete()   # try again next minute
        finally:
            _running.release()
            close_old_connections()
    threading.Thread(target=run, daemon=True).start()
    return None


# ---------- pages ----------

def digests(request):
    ds = DigestSettings.get()
    if not may_see(request.user, ds):
        raise PermissionDenied
    manage = can(request.user, "digest.edit")
    today = timezone.localdate()
    last = week_start(today) - datetime.timedelta(days=7)
    if request.method == "POST":
        if not manage:
            raise PermissionDenied
        if request.POST.get("kind") == "make":
            try:
                start = week_start(datetime.date.fromisoformat(request.POST.get("week", "")))
            except ValueError:
                start = last
            digest = make(min(start, week_start(today)), by=request.user)
            messages.success(request, f"اتعمل تقرير أسبوع {start:%d/%m} واتبعت للي بيستلموه.")
            return redirect(reverse("digest_file", args=[digest.pk]))
        _save(request, ds)
        return redirect("digests")
    types = [t for t in report_types().values() if not t.by_chain]
    return render(request, "quality/digests.html", {
        "ds": ds, "manage": manage, "rows": WeeklyDigest.objects.select_related("created_by")[:52],
        "types": types, "chosen": kinds(ds) if ds.kinds else [], "jobs": [(c, r.name) for c, r in roles().items()],
        "days": [(d, WEEKDAYS[d]) for d in WEEK_ORDER], "weeks": [last - datetime.timedelta(days=7 * i)
                                                              for i in range(-1, 8)],
        "last": last, "next_week": due_week(ds, timezone.now()),
    })


def _save(request, ds):
    post = request.POST
    ds.enabled = bool(post.get("enabled"))
    ds.weekday = int(post["weekday"]) if post.get("weekday", "").isdigit() and int(post["weekday"]) < 7 else 5
    try:
        ds.send_time = datetime.time.fromisoformat(post.get("send_time") or "09:00")
    except ValueError:
        ds.send_time = datetime.time(9, 0)
    keys = {t.key for t in report_types().values() if not t.by_chain}
    ds.kinds = [k for k in post.getlist("kinds") if k in keys]
    ds.roles = [c for c in post.getlist("roles") if c in roles()]
    ds.include_plan = bool(post.get("include_plan"))
    ds.include_due = bool(post.get("include_due"))
    ds.include_approval = bool(post.get("include_approval"))
    ds.include_departments = bool(post.get("include_departments"))
    ds.include_capa = bool(post.get("include_capa"))
    ds.save()
    messages.success(request, "اتحفظت إعدادات التقرير الأسبوعي.")


def digest_file(request, pk):
    if not may_see(request.user):
        raise PermissionDenied
    digest = get_object_or_404(WeeklyDigest, pk=pk)
    try:
        f = digest.pdf.open("rb")
    except (FileNotFoundError, ValueError):
        raise Http404
    resp = FileResponse(f, content_type="application/pdf")
    resp["Content-Disposition"] = f'inline; filename="weekly-{digest.week_start:%Y%m%d}.pdf"'
    return resp
