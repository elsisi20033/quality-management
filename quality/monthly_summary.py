"""«ملخص الشهر»: Claude writes a short paragraph per branch about its month, through the MCP connection (the tools
`monthly_summary_task` and `save_monthly_summary` in mcp_server/remote.py, run by a monthly scheduled task in
Claude). The paragraph shows at the top of the branch's monthly report.

How it goes in is set in «التقرير الشهري» (MonthlySettings.summary_mode):

- «review»: it waits on the page «ملخص الشهر» until a manager reads it, edits it if needed and approves it;
- «auto»: it goes in the report as soon as it is written;
- «off»: nothing is taken.

When a branch's report for that month is already made, it is made again with the paragraph (same file and link)."""
import datetime

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from . import alerts
from .models import Branch, MonthlyReport, MonthlySettings, MonthlySummary, Notification
from .monthly import first_of, managers, month_label, prev_month
from .permissions import can, require

MOST_CHARS = 3000   # a paragraph longer than this is cut


def approved_text(branch, month):
    """The approved paragraph of `branch` for `month`, or "" (what the monthly report shows)."""
    s = MonthlySummary.objects.filter(branch=branch, month=first_of(month), status="approved").first()
    return s.text if s else ""


def default_month(today=None):
    """The month that just ended."""
    return prev_month(first_of(today or timezone.localdate()))


def task(month=None):
    """What Claude needs to write the summaries: the mode, what to write, the month and its branches, and what is
    already written."""
    ms = MonthlySettings.get()
    month = first_of(month or default_month())
    written = {s.branch_id: s for s in MonthlySummary.objects.filter(month=month)}
    return {
        "mode": ms.summary_mode, "mode_label": ms.get_summary_mode_display(), "instructions": ms.summary_hint,
        "month": month, "month_label": month_label(month),
        "branches": [{"id": b.pk, "name": b.name,
                      "written": written[b.pk].status if b.pk in written else None}
                     for b in Branch.objects.filter(active=True)],
    }


def remake_report(branch, month):
    """Make the branch's report for `month` again (with the paragraph), when it was already made."""
    if MonthlyReport.objects.filter(branch=branch, month=first_of(month)).exists():
        from .monthly import make_one
        make_one(branch, month)


def save(branch, month, text, user):
    """Keeps the paragraph Claude wrote. Returns the MonthlySummary (None when the summary is switched off)."""
    ms = MonthlySettings.get()
    if ms.summary_mode == "off":
        return None
    month = first_of(month)
    auto = ms.summary_mode == "auto"
    before_drafts = MonthlySummary.objects.filter(month=month, status="draft").exists()
    s, _ = MonthlySummary.objects.update_or_create(branch=branch, month=month, defaults={
        "text": text.strip()[:MOST_CHARS], "written_by": user, "written_at": timezone.now(),
        "status": "approved" if auto else "draft", "approved_by": None,
        "approved_at": timezone.now() if auto else None})
    if auto:
        remake_report(branch, month)
    elif not before_drafts:   # the first one of the month: tell the managers once
        _tell_ready(month, ms)
    return s


def _tell_ready(month, ms):
    text = alerts.text("monthly.summary_ready", الشهر=month_label(month))
    if not text:
        return
    url = reverse("monthly_summaries") + f"?month={month:%Y-%m}"
    Notification.objects.bulk_create([Notification(user=u, url=url, text=text[:300]) for u in managers(ms)])


def approve(s, user, text=None):
    """A manager approves the paragraph (after editing it, when `text` is given); the report is made again."""
    if text is not None:
        s.text = text.strip()[:MOST_CHARS]
    s.status, s.approved_by, s.approved_at = "approved", user, timezone.now()
    s.save()
    remake_report(s.branch, s.month)


def _month_of(raw, today):
    try:
        return first_of(datetime.date.fromisoformat((raw or "") + "-01"))
    except ValueError:
        return default_month(today)


@require("digest.edit")
def monthly_summaries(request):
    """«ملخص الشهر»: the paragraphs of a month, to read, edit and approve (or take away)."""
    today = timezone.localdate()
    month = _month_of(request.GET.get("month") or request.POST.get("month"), today)
    here = reverse("monthly_summaries") + f"?month={month:%Y-%m}"
    if request.method == "POST":
        if not can(request.user, "digest.edit"):
            raise PermissionDenied
        _post(request, month)
        return redirect(here)
    rows = list(MonthlySummary.objects.filter(month=month).select_related("branch", "written_by", "approved_by"))
    months = [first_of(today)]
    for _ in range(11):
        months.append(prev_month(months[-1]))
    return render(request, "quality/monthly_summaries.html", {
        "ms": MonthlySettings.get(), "month": month, "month_label": month_label(month), "rows": rows,
        "drafts": sum(1 for s in rows if s.status == "draft"),
        "months": [(m, month_label(m)) for m in months],
    })


def _post(request, month):
    action = request.POST.get("action", "")
    if action == "approve_all":
        drafts = list(MonthlySummary.objects.filter(month=month, status="draft").select_related("branch"))
        for s in drafts:
            approve(s, request.user)
        messages.success(request, f"اتوافق على {len(drafts)} ملخص، والتقارير اللي اتعملت اتعملت تاني بيهم.")
        return
    s = MonthlySummary.objects.filter(pk=request.POST.get("id"), month=month).select_related("branch").first()
    if s is None:
        return
    text = request.POST.get("text", "")
    if action == "approve":
        if not text.strip():
            messages.error(request, "الملخص فاضي.")
            return
        approve(s, request.user, text)
        messages.success(request, f"اتوافق على ملخص {s.branch.name}.")
    elif action == "save":
        if text.strip():
            s.text = text.strip()[:MOST_CHARS]
            s.save(update_fields=["text"])
            if s.status == "approved":
                remake_report(s.branch, s.month)
            messages.success(request, f"اتحفظ ملخص {s.branch.name}.")
    elif action == "delete":
        branch = s.branch
        s.delete()
        remake_report(branch, month)
        messages.success(request, f"اتشال ملخص {branch.name} (موجود في المحذوفات).")
