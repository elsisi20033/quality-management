"""«إعدادات الاعتماد»: each report's stages, deadlines and escalation (who gets each alert: quality/alerts/)."""
from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.urls import reverse

from .. import workflow
from ..models import (
    ApprovalPolicy,
    Claim,
    report_types,
    rtype,
)
from ..permissions import can, require
from . import settings_steps

# ---------- settings ----------

# not in the form: saved by _routing (`routes`: from the alerts' settings, workflow/report_copies.py)
ROUTING_FIELDS = ["routes", "escalations", "ops_reviewers", "choice_depts"]


MAX_STEPS = 6


class PolicyForm(forms.ModelForm):
    class Meta:
        model = ApprovalPolicy
        exclude = ["updated_by", "kind", *ROUTING_FIELDS]
        labels = {"visit_approval": "اعتماد التقرير (من المعتمد)",
                  "capa_review": "مراجعة الإجراء التصحيحي (من المعتمد)",
                  "working_days": "الساعات أيام العمل بس (من غير أيام الإجازة)",
                  "require_photo": "صورة إجبارية على أي بند تقييمه «خطأ»",
                  "approve_hours": "مدة الاعتماد (المعتمد)",
                  "fix_hours": "مدة تعديل التقرير المرفوض (صاحبه)",
                  "review_hours": "مدة مراجعة الإجراء (المعتمد)",
                  "capa_remind_hours": "تذكير قبل ما المدة تخلص بـ",
                  "capa_close_hours": "قفل الزيارة لو مفيش إجراء بعد",
                  "dept_hours": "مدة رد الإدارة على البند",
                  "photo_later_days": "الصورة تستنى معاد التصليح لحد",
                  "effect_days": "المشكلة تتحسب رجعت لو اتكررت خلال",
                  "habit_count": "لو الفرع قفل من غير إجراء تصحيحي", "habit_days": "ده لو حصل في آخر",
                  "sector_rejects": "لو الإجراء اترفض"}
        help_texts = {"visit_approval": "لو اتقفل: التقرير بيروح لمدير الفرع على طول بعد الحفظ",
                      "working_days": "أيام الإجازة بتتحدد من «الإعدادات › أيام الإجازة والزيارة الليلية»."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["capa_remind_hours"].required = False   # empty = no reminder
        self.fields["capa_close_hours"].required = False    # empty = never closes by itself
        # numbers added later: a form sent without them (an older page) keeps the saved value
        for f in self.KEEP_IF_EMPTY:
            self.fields[f].required = False

    KEEP_IF_EMPTY = ("photo_later_days", "dept_hours", "effect_days", "habit_count", "habit_days", "capa_unsent_hours",
                     "root_after")

    def clean_capa_remind_hours(self):
        return self.cleaned_data.get("capa_remind_hours") or 0

    def clean_capa_close_hours(self):
        return self.cleaned_data.get("capa_close_hours") or 0

    def clean(self):
        data = super().clean()
        for f in self.KEEP_IF_EMPTY:
            if data.get(f) is None:
                data[f] = getattr(self.instance, f)
        for f in ApprovalPolicy.HOURS:
            if data.get(f) is not None and not 1 <= data[f] <= 720:
                self.add_error(f, "من 1 لـ 720 ساعة.")
        if data.get("capa_remind_hours") is not None and data["capa_remind_hours"] > 72:
            self.add_error("capa_remind_hours", "من 0 لـ 72 ساعة.")
        for f, low, high in (("photo_later_days", 0, 365), ("effect_days", 1, 365), ("habit_days", 1, 365), ("habit_count", 0, 50),
                             ("capa_unsent_hours", 0, 72), ("root_after", 0, 20)):
            if data.get(f) is not None and not low <= data[f] <= high:
                self.add_error(f, f"من {low} لـ {high}.")
        close, capa = data.get("capa_close_hours"), data.get("capa_hours")
        if close and capa is not None and close <= capa:
            self.add_error("capa_close_hours", f"لازم تكون أكتر من مدة كتابة الإجراء ({capa} ساعة) — أو 0.")
        elif close and close > 720:
            self.add_error("capa_close_hours", "من 0 لـ 720 ساعة.")
        return data


def _jobs():
    """Jobs of the organisation chart that can be chosen (not the system admin)."""
    from ..permissions import roles
    return [(code, r.name) for code, r in roles().items() if code != "admin"]


def _audiences():
    return [*workflow.AUDIENCES, *((f"role:{code}", name) for code, name in _jobs())]


def _departments():
    """The departments that can be offered to the branch for «المشكلة تبع إدارة تانية»."""
    from ..models import Department
    return list(Department.working())


def _routing(post, pol):
    """Read the routing part of the form into `pol`. Returns errors."""
    valid = {code for code, _ in _audiences()}
    pick = lambda key, ok: [v for v in dict.fromkeys(post.getlist(key)) if v in ok]
    pol.ops_reviewers = pick("ops_reviewers", valid)
    pol.choice_depts = [int(v) for v in pick("choice_depts", {str(d.pk) for d in _departments()})]
    if pol.ops_review and not pol.ops_reviewers:
        errors_ops = ["اعتماد التشغيل: اختار مين بيعتمد الإجراء."]
    else:
        errors_ops = []
    steps, errors = [], []
    for n in range(MAX_STEPS):
        raw = post.get(f"esc_hours_{n}", "").strip()
        to = pick(f"esc_to_{n}", valid)
        if not raw:
            continue
        if not raw.isdigit() or not 1 <= int(raw) <= 720:
            errors.append(f"ميعاد التصعيد «{raw}» لازم يكون من 1 لـ 720 ساعة.")
            continue
        if not to:
            errors.append(f"التصعيد بعد {raw} ساعة: اختار هيروح لمين.")
            continue
        steps.append({"hours": int(raw), "to": to})
    hours = [st["hours"] for st in steps]
    if len(set(hours)) != len(hours):
        errors.append("كل خطوة تصعيد لازم يكون ليها ميعاد مختلف.")
    pol.escalations = sorted(steps, key=lambda st: st["hours"])
    return errors_ops + errors


@require("approval_settings.view")
def approval_settings(request):
    kind = request.POST.get("report") or request.GET.get("report") or "quality"
    kind = kind if kind in report_types() else "quality"
    chain = rtype(kind).by_chain
    pol = ApprovalPolicy.get(kind)
    form = PolicyForm(request.POST or None, instance=pol)
    errors = []
    if request.method == "POST":
        if not can(request.user, "approval_settings.edit"):
            raise PermissionDenied
        if form.is_valid():
            pol = form.save(commit=False)
            if request.POST.get("routing"):
                errors = _routing(request.POST, pol)
            if not errors:
                pol.updated_by = request.user
                pol.save()
                messages.success(request, f"اتحفظت إعدادات اعتماد {rtype(kind).name}. المدد الجديدة بتتطبق على "
                                          "الخطوات اللي هتبدأ من دلوقتي.")
                warning = settings_steps.late_warning(pol)
                if warning and pol.enabled:
                    messages.warning(request, warning)
                return redirect(reverse("approval_settings") + ("" if kind == "quality" else f"?report={kind}"))
    return render(request, "quality/approval_settings.html", {
        "form": form, "pol": pol, "errors": errors, "kind": kind, "kind_label": rtype(kind).name, "chain": chain,
        "kinds": [(k, t.label, ApprovalPolicy.get(k).enabled) for k, t in report_types().items()],
        "claim_kinds": Claim.KINDS if can(request.user, "claim_settings.edit") else [],
        "steps": settings_steps.steps(form, pol, kind), "extras": settings_steps.extras(form),
        "audiences": _audiences(),
        "escalations": settings_steps.escalations(pol, MAX_STEPS), "ops_chosen": pol.ops_reviewers or ["ops"],
        "all_depts": _departments(),
        "days_off": settings_steps.days_off(), "can_edit": can(request.user, "approval_settings.edit"),
        "approvers_label": settings_steps.who(kind, "approve"), "capa_label": settings_steps.who(kind, "capa"),
    })
