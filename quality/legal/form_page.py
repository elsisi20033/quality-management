"""Recording a محضر, and editing it (e.g. when a ruling comes out)."""
from django.contrib import messages
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from ..dates import day_of
from ..models import Branch, LegalCase
from ..permissions import allowed_branches, require
from . import rulings
from .common import locked, scoped

WORDS = ("kind", "authority", "partial_no", "appeal_no")   # the fields typed as they are


def _as_saved(case):
    """What the form starts with: the record's fields, or today's date for a new one."""
    if case is None:
        return {"made_on": timezone.localdate().isoformat()}
    return {"made_on": case.made_on.isoformat(), "branch": str(case.branch_id),
            "hearing_on": case.hearing_on.isoformat() if case.hearing_on else "",
            **{name: getattr(case, name) for name in WORDS}}


def _branches(user, case):
    """The branches to choose from: every working one this person has, and the record's own even if it was stopped."""
    own = Q(pk=case.branch_id) if case else Q(pk=None)
    return Branch.objects.filter(own | Q(pk__in=allowed_branches(user).filter(active=True)))


def _check(d, branches, wrong):
    """The first two cards, checked: {field: value to save}."""
    branch = branches.filter(pk=d["branch"]).first() if d["branch"].isdigit() else None
    made_on, hearing_on = day_of(d["made_on"]), day_of(d["hearing_on"])
    if not made_on:
        wrong("made_on", "اختار تاريخ تحرير المحضر.")
    elif made_on > timezone.localdate():
        wrong("made_on", "تاريخ تحرير المحضر لسه مجاش.")
    if not branch:
        wrong("branch", "اختار الفرع.")
    if not d["kind"]:
        wrong("kind", "اكتب نوع القضية.")
    if not d["authority"]:
        wrong("authority", "اكتب الجهة المحررة.")
    if d["hearing_on"] and not hearing_on:
        wrong("hearing_on", "تاريخ الجلسة مش صح.")
    elif hearing_on and made_on and hearing_on < made_on:
        wrong("hearing_on", "تاريخ الجلسة قبل تاريخ تحرير المحضر.")
    return {"branch": branch, "made_on": made_on, "hearing_on": hearing_on, **{name: d[name] for name in WORDS}}


def _version(case):
    """Changes with every save: tells whether somebody saved the record after this form was opened."""
    return case.updated_at.isoformat() if case else ""


@require("legal.edit")
def legal_form(request, pk=None):
    case = get_object_or_404(scoped(request.user), pk=pk) if pk else None
    branches, errors = _branches(request.user, case), []
    wrong = lambda field, text: errors.append({"field": field, "text": text})
    if request.method != "POST":
        return _page(request, case, branches, _as_saved(case), rulings.both(case), errors)

    d = {name: request.POST.get(name, "").strip() for name in ("made_on", "branch", "hearing_on")}
    for name in WORDS:
        d[name] = request.POST.get(name, "").strip()[:LegalCase._meta.get_field(name).max_length]
    degrees = rulings.both(case, request.POST)
    values = _check(d, branches, wrong)
    for ruling in degrees:
        text, ending, penalties = rulings.read(ruling, wrong)
        values.update({f"{ruling['degree']}_text": text, f"{ruling['degree']}_ending": ending,
                       f"{ruling['degree']}_penalties": penalties})
    if not errors:
        with transaction.atomic():
            record = locked(request.user, pk) if pk else LegalCase(created_by=request.user)
            if pk and request.POST.get("seen") != _version(record):
                case = record
                wrong("", "حد عدّل المحضر ده بعد ما فتحته، فماتحفظش حاجة. افتحه في صفحة تانية وشوف اللي اتغيّر، "
                          "ولو اللي كاتبه هنا هو الصح احفظ تاني.")
            else:
                for name, value in values.items():
                    setattr(record, name, value)
                record.updated_by = request.user
                record.save()
        if not errors:
            messages.success(request, "اتعدّل المحضر." if pk else "اتحفظ المحضر.")
            return redirect("legal_detail", pk=record.pk)
    return _page(request, case, branches, d, degrees, errors)


def _page(request, case, branches, d, degrees, errors):
    return render(request, "quality/legal/form.html", {
        "c": case, "d": d, "branches": branches, "degrees": degrees, "errors": errors, "seen": _version(case),
        "today": timezone.localdate()})
