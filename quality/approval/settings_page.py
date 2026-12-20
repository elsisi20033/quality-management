"""«إعدادات الاعتماد»: each report's stages, deadlines, who is told and escalation."""
from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.urls import reverse

from .. import workflow
from ..models import (
    ApprovalPolicy,
    report_types,
    rtype,
)
from ..permissions import can, report_cap, require

# ---------- settings ----------

ROUTING_FIELDS = ["routes", "escalations", "rejects_to", "ops_reviewers"]


MAX_STEPS = 6


class PolicyForm(forms.ModelForm):
    class Meta:
        model = ApprovalPolicy
        exclude = ["updated_by", "kind", *ROUTING_FIELDS]
        labels = {"visit_approval": "اعتماد التقرير (من المعتمد)",
                  "capa_review": "مراجعة الإجراء التصحيحي (من المعتمد)",
                  "require_photo": "صورة إجبارية على أي بند تقييمه «خطأ»",
                  "approve_hours": "مدة الاعتماد (المعتمد)",
                  "fix_hours": "مدة تعديل التقرير المرفوض (صاحبه)",
                  "review_hours": "مدة مراجعة الإجراء (المعتمد)"}
        help_texts = {"visit_approval": "لو اتقفل: التقرير بيروح لمدير الفرع على طول بعد الحفظ"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["capa_remind_hours"].required = False   # empty = no reminder
        self.fields["capa_close_hours"].required = False    # empty = never closes by itself
        # numbers added later: a form sent without them (an older page) keeps the saved value
        for f in self.KEEP_IF_EMPTY:
            self.fields[f].required = False

    KEEP_IF_EMPTY = ("dept_hours", "effect_days", "habit_count", "habit_days")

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
        for f, low, high in (("effect_days", 1, 365), ("habit_days", 1, 365), ("habit_count", 0, 50)):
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


def _routing(post, pol):
    """Read the routing part of the form into `pol`. Returns errors."""
    valid = {code for code, _ in _audiences()}
    pick = lambda key, ok: [v for v in dict.fromkeys(post.getlist(key)) if v in ok]
    pol.routes = {code: pick(f"route_{code}", valid) for code, *_ in workflow.EVENTS}
    pol.rejects_to = pick("rejects_to", valid)
    pol.ops_reviewers = pick("ops_reviewers", valid)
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
                return redirect(reverse("approval_settings") + ("" if kind == "quality" else f"?report={kind}"))
    f = form
    sections = [
        ("الاعتماد لـ" + rtype(kind).name, "", [f["enabled"]]),
        ("مراحل الإجراء", "شغّل أو اقفل كل مرحلة: المرحلة المقفولة بتتعدّى والطلب بيروح للي بعدها، "
                          "والزيارة بتتقفل بعد آخر مرحلة شغالة.",
         [f["visit_approval"], f["capa"], f["ops_review"], f["capa_review"], f["require_photo"], f["capa_photo"]]),
        ("المرحلة 2: اعتماد الزيارة", "لو المدة خلصت: يا تتعمد تلقائي، يا يوصل تنبيه «المدة خلصت» (من «التنبيهات» تحت).",
         [f["approve_hours"], f["auto_approve"], f["fix_hours"]]),
        ("المرحلة 3 و4: الإجراء التصحيحي", "", [f["capa_hours"], f["capa_remind_hours"], f["capa_close_hours"], f["review_hours"],
                                               f["auto_accept"], f["capa_fix_hours"]]),
        ("اعتماد التشغيل للإجراء التصحيحي", "بيشتغل لو «اعتماد الإجراء التصحيحي من التشغيل» متعلّم فوق. "
                                             "الرفض بيرجّع البنود لمدير الفرع وبيتحسب في عدد مرات الرفض.",
         [f["ops_hours"], f["ops_auto_pass"]]),
        ("الغياب", "البديل بيتحدد من صفحة المستخدم الغايب («البديل وقت الغياب»): بياخد خطواته وتنبيهاته في المدة دي.",
         [f["step_in"]]),
        ("صفحة الإجراء التصحيحي", "شكل الصفحة لمدير الفرع وهو بيكتب الإجراء.", [f["capa_steps"], f["capa_shared"]]),
        ("نوع السبب والإدارة المسؤولة", "القائمة وإدارة كل نوع بتتظبط من «الإعدادات › أنواع الأسباب». البنود اللي "
                                        "بتتبعت للإدارات بتظهر في «بنود الإدارات».",
         [f["cause_types"], f["dept_routing"], f["dept_hours"]]),
        ("بنود مسؤولية الإدارات", "البند بياخد «الإدارة المسؤولة» من «الفروع والبنود» (زي التوصيل والتغليف "
                                  "للدليفري): مابيدخلش في نسبة الفرع وبيطلع نسبة للإدارة لوحدها. مدة رد الإدارة هي "
                                  "اللي فوق، وبنودها في «بنود الإدارات».",
         [f["owned_route"], f["owned_review"]]),
        ("بعد الإجراء التصحيحي", "التأكد من التنفيذ بيظهر في صفحة الزيارة الجديدة للي عملها. «فعالية الإجراء» بتظهر "
                                 "في اللوحة والتقرير الأسبوعي.",
         [f["verify"], f["effect_days"], f["habit_count"], f["habit_days"]]),
        ("حساب الساعات", "", [f["working_days"]]),
    ]
    audiences = _audiences()
    routes = [{"code": code, "label": label, "always": always, "chosen": workflow.route(pol, code)}
              for code, label, always, _ in workflow.EVENTS]
    steps = [*pol.steps(), *([{}] * max(1, MAX_STEPS - len(pol.steps())))][:MAX_STEPS]
    return render(request, "quality/approval_settings.html", {
        "form": form, "sections": sections, "pol": pol, "errors": errors, "kind": kind,
        "kinds": [(k, t.label, ApprovalPolicy.get(k).enabled) for k, t in report_types().items()],
        "kind_label": rtype(kind).name, "chain": chain,
        "default_approver": (f"مديرين صاحب {'الزيارة' if kind == 'visit' else 'التقرير'} في الهيكل" if chain
                             else "مدير الجودة"),
        "approvers_label": _who(kind, "approve"), "capa_label": _who(kind, "capa"),
        "jobs": _jobs(), "audiences": audiences, "routes": routes, "steps": steps,
        "ops_chosen": pol.ops_reviewers or ["ops"],
        "flow": [("التسجيل", True, "صاحب التقرير"),
                 ("الاعتماد", pol.visit_approval, _who(kind, "approve")),
                 ("الإجراء التصحيحي", pol.capa, _who(kind, "capa")),
                 ("اعتماد التشغيل", pol.capa and pol.ops_review,
                  "، ".join(workflow.audience_label(c) for c in pol.ops_reviewers or ["ops"])),
                 ("مراجعة الإجراء", pol.capa and pol.capa_review, _who(kind, "approve")),
                 ("قفل الزيارة", True, "")],
    })


def _who(kind, action):
    """The jobs with the report's «يعتمد» / «إجراء تصحيحي» box."""
    from ..permissions import role_caps, roles
    cap = report_cap(kind, action)
    names = [r.name for code, r in roles().items() if code != "admin" and cap in role_caps(code)]
    return "، ".join(names) or "محدش (مدير النظام)"
