"""How «إعدادات الاعتماد» is laid out (settings_page.py reads and saves it): the five steps a report goes through,
each with its switch, a one-line summary, the settings people change, and the rest under «اختيارات أكتر»; then the
parts that belong to no single step (escalation, departments' items, counting the hours)."""
from .. import workflow
from ..permissions import report_cap

# (the switch's field = the step's key, title, who does it, the settings people change, the ones under «اختيارات أكتر»)
# `who`: a permission action («approve» / «capa»), or None (worked out in _who_does)
STEPS = [
    ("visit_approval", "اعتماد التقرير", "approve", ["approve_hours", "auto_approve"], ["fix_hours", "require_photo"]),
    ("capa", "الإجراء التصحيحي", "capa", ["capa_hours", "capa_photo"],
     ["send_ready", "photo_later_days", "capa_remind_hours", "capa_unsent_hours", "capa_close_hours", "capa_fix_hours", "cause_types", "root_after",
      "capa_steps", "capa_shared"]),
    ("ops_review", "اعتماد التشغيل", None, ["ops_hours", "ops_auto_pass"], []),
    ("capa_review", "مراجعة الإجراء", "approve", ["review_hours", "auto_accept"], []),
    ("verify", "التأكد في الزيارة اللي بعدها", None, ["effect_days"], []),
]
# steps that only exist while the corrective action does
AFTER_CAPA = ("ops_review", "capa_review", "verify")

# the word after a number's box (every other number is hours)
UNITS = {"photo_later_days": "يوم", "effect_days": "يوم", "habit_days": "يوم", "habit_count": "مرة", "root_after": "إجراء"}

# (key, title, help, fields) of the parts under the steps
EXTRAS = [
    ("depts", "بنود الإدارات", "البند اللي سببه أو مسؤوليته على إدارة تانية (زي الدليفري أو الصيانة) بيروح لها ترد عليه.",
     ["dept_choice", "dept_after_review", "dept_routing", "dept_hours", "owned_route", "owned_review"]),
    ("hours", "حساب الساعات والغياب", "", ["working_days", "step_in"]),
]


def who(kind, action):
    """The jobs with the report's «يعتمد» / «إجراء تصحيحي» box."""
    from ..permissions import role_caps, roles
    cap = report_cap(kind, action)
    names = [r.name for code, r in roles().items() if code != "admin" and cap in role_caps(code)]
    return "، ".join(names) or "محدش (مدير النظام)"


def _who_does(key, action, pol, kind):
    if action:
        return who(kind, action)
    if key == "ops_review":
        return "، ".join(workflow.audience_label(c) for c in pol.ops_reviewers or ["ops"])
    return "اللي بيعمل الزيارة الجديدة"


def _number(value, unit):
    """A number inside isolates, so it reads right inside the Arabic line."""
    return f"\u2068{value}\u2069 {unit}"


def _summary(key, pol):
    """The step in one line, as saved: «المدة 12 ساعة، وبعدها يتعمد لوحده»."""
    if key == "visit_approval":
        return f"المدة {_number(pol.approve_hours, 'ساعة')}، " + (
            "وبعدها يتعمد لوحده" if pol.auto_approve else "وبعدها يوصل تنبيه")
    if key == "capa":
        return f"المدة {_number(pol.capa_hours, 'ساعة')}، " + (
            "والصورة إجبارية" if pol.capa_photo else "والصورة اختياري")
    if key == "ops_review":
        return f"المدة {_number(pol.ops_hours, 'ساعة')}، " + (
            "وبعدها يعدّي لوحده" if pol.ops_auto_pass else "وبعدها يوصل تنبيه")
    if key == "capa_review":
        return f"المدة {_number(pol.review_hours, 'ساعة')}، " + (
            "وبعدها يتقبل لوحده" if pol.auto_accept else "وبعدها يوصل تنبيه")
    return f"المشكلة تتحسب رجعت خلال {_number(pol.effect_days, 'يوم')}"


def _fields(form, names):
    """The bound fields with the word after each number's box."""
    return [{"f": form[name], "unit": UNITS.get(name, "ساعة")} for name in names]


def steps(form, pol, kind):
    """The five steps for the page."""
    out = []
    for n, (key, title, action, basic, more) in enumerate(STEPS, 1):
        out.append({"key": key, "n": n, "title": title, "switch": form[key], "who": _who_does(key, action, pol, kind),
                    "summary": _summary(key, pol), "basic": _fields(form, basic), "more": _fields(form, more),
                    # «مين بيعتمد» of the operations step is a choice of jobs, drawn by the page
                    "more_count": len(more) + (key == "ops_review"), "after_capa": key in AFTER_CAPA,
                    "wrong": any(form[name].errors for name in (*basic, *more)),
                    "more_wrong": any(form[name].errors for name in more)})
    return out


def extras(form):
    """The parts under the steps."""
    return [{"key": key, "title": title, "help": help_text, "fields": _fields(form, names),
             "wrong": any(form[name].errors for name in names)} for key, title, help_text, names in EXTRAS]


def _names(codes):
    return "، ".join(workflow.audience_label(c) for c in codes)


def escalations(pol, most):
    """The escalation steps: the saved ones, then empty ones up to `most` (shown under «خطوة تصعيد كمان»)."""
    late = pol.steps_after_close()
    saved = [{"n": n, "hours": step["hours"], "to": step["to"], "names": _names(step["to"]), "late": step in late}
             for n, step in enumerate(pol.steps()[:most])]
    empty = [{"n": n, "hours": "", "to": [], "names": ""} for n in range(len(saved), most)]
    return {"saved": saved, "empty": empty, "warning": late_warning(pol)}


def late_warning(pol):
    """The warning when escalation steps come after the report closes by itself; "" when none does."""
    late = pol.steps_after_close()
    if not late:
        return ""
    hours = " و".join(f"\u2068{step['hours']}\u2069" for step in late)
    return (f"التصعيد بعد {hours} ساعة مش هيلحق يتبعت: الزيارة اللي مفيهاش إجراء بتتقفل لوحدها بعد "
            f"{_number(pol.capa_close_hours, 'ساعة')}. خلّي ميعاد التصعيد أقل من كده، أو زوّد مدة القفل.")


def days_off():
    """The names of the days off («الجمعة والسبت»), from the general settings."""
    from ..general import current
    from ..models import WEEKDAYS
    return " و".join(WEEKDAYS[int(d)] for d in sorted(current().weekend or []))
