"""«بلاغ جديد»: a branch writes one problem or several and sends them together; each becomes a claim of its own. It warns
when one is already open about the same thing. The page's script (claims-form.js) sends it and gets JSON back, so what was
written stays on the phone when the connection is weak. Reading one problem of the form is in form_problem.py."""
from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import redirect, render, resolve_url
from django.template.loader import render_to_string

from ..models import Branch, Claim, ClaimSettings, ClaimStaffProblem, ClaimUrgency
from ..permissions import allowed_branches, require
from .charge import item_groups
from .common import ready_kinds, route_departments
from .flow import open_batch, open_claim
from .form_problem import Problem


def _known(branch, kind):
    """The equipment (or subjects) this branch reported before, to pick from while typing."""
    return sorted(set(Claim.objects.filter(branch=branch, kind=kind).values_list("equipment", flat=True)))


def _send(user, branch, problems):
    """Opens the claims. Returns (what to say, the page to open after)."""
    if len(problems) > 1:
        batch = open_batch(user, branch, [(p.photos, p.fields()) for p in problems])
        return f"اتبعت \u2066{len(problems)}\u2069 بلاغات، وكل واحد رايح لجهته.", ("claim_batch", batch.pk)
    claim = open_claim(user, branch, problems[0].photos, **problems[0].fields())
    said = "البلاغ اتبعت للموافقة." if claim.state == "approve" else f"البلاغ وصل {claim.side}."
    return said, ("claim_detail", claim.pk)


def by_script(request):
    """Sent by the page's script (QAOffline.send), which waits for JSON."""
    return request.headers.get("X-Entry-Sync") == "1"


def _open(request, page):
    """Opens `page` (a url's name and its arguments): the script is told its address and opens it itself."""
    if by_script(request):
        return JsonResponse({"ok": True, "url": resolve_url(*page)})
    return redirect(*page)


def _wrong_answer(problems, branch, too_many, s):
    """What the script shows: the errors of the whole form, and for each problem the box to put in its card."""
    errors = [f"أقصى عدد مشاكل في المرة {s.max_problems}."] if too_many else []
    errors += [] if branch else ["اختار الفرع."]
    boxes = [{"row": p.n, "html": render_to_string("quality/claims/_problem_wrong.html", {"p": p}).strip()} for p in problems]
    return JsonResponse({"errors": errors, "fields": boxes}, status=422)


@require("claim.edit")
def claim_new(request):
    s = ClaimSettings.get()
    ready = ready_kinds(s)
    first = request.GET.get("kind") or next(iter(ready), "")
    rows = request.POST.getlist("row") or [""]   # one problem without a number: the form's fields as they are
    problems = ([Problem(n, request.POST, request.FILES) for n in rows] if request.method == "POST"
                else [Problem("0", {"p0-kind": first})])
    if any(p.kind not in ready for p in problems):
        messages.error(request, "النوع ده من البلاغات مقفول، أو لسه إدارته متحددتش في الإعدادات.")
        return _open(request, ["claims"])
    branches = list(allowed_branches(request.user, Branch.objects.filter(active=True)))
    picked = request.POST.get("branch") or request.GET.get("branch")
    branch = next((b for b in branches if str(b.pk) == picked), None)
    if not picked and len(branches) == 1:   # someone of one branch isn't asked for it
        branch = branches[0]
    lists = {"urgencies": list(ClaimUrgency.objects.filter(active=True)),
             "staff_problems": list(ClaimStaffProblem.objects.filter(active=True)),
             "departments": route_departments(s) if "operations" in ready else [],
             "groups": item_groups(branch, s) if branch and not s.quality_decides else []}   # else the quality team picks it
    too_many = len(problems) > s.max_problems
    if request.method == "POST" and branch and not too_many:
        for p in problems:
            p.check(branch, s, lists)
        if not any(p.errors or p.same for p in problems):
            said, page = _send(request.user, branch, problems)
            messages.success(request, said)
            return _open(request, page)
    if request.method == "POST" and by_script(request):
        return _wrong_answer(problems, branch, too_many, s)
    return render(request, "quality/claims/form.html", {
        "kinds": [(code, label, Claim.ICONS[code]) for code, label in Claim.KINDS if code in ready], "s": s,
        "branches": branches, "branch": branch, "problems": problems, "blank": Problem("__n__", {"p__n__-kind": first}),
        "known": [(kind, _known(branch, kind)) for kind in ("maintenance", "operations")] if branch else [],
        "too_many": too_many, "wrong": any(p.errors for p in problems), "same": any(p.same for p in problems),
        "lost_photos": bool(request.FILES), "first": first, **lists})
