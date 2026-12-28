"""«تنبيهات الشكاوى»: every alert a complaint sends, and its settings.

Each alert (ALERTS) can be switched off, sent to other people and given another text from
«الإعدادات › إعدادات الشكاوى › التنبيهات» and «الإعدادات › التنبيهات» (quality/alerts/). What isn't changed there
is sent as written below.

Who can get an alert (WHO), besides any job of the organisation chart («role:<code>»):
the department responsible for the complaint, the branch, its operations managers, the quality supervisors of
food safety and the follow-up team. The text may hold fields in braces ({رقم}، {الفرع} …) that are filled in for
each complaint."""
from .. import alerts
from ..alerts.registry import Alert
from ..permissions import allowed_branches, can, role_choices
from .answering import answerers
from .telling import OPS, _ops_people, _people, _staff, branch_people, departments, safety_pool, tell

# ── who can be told ────────────────────────────────────────────────────────────────────────────────────────────

WHO = [
    ("department", "الإدارة المسؤولة عن الشكوى (الوظايف المختارة ليها في «المسؤولين والإدارات»)"),
    ("branch", "الفرع صاحب الشكوى (اللي بيكتب الإجراء التصحيحي)"),
    ("ops", "مديرين التشغيل بتوع الفرع (حسب الهيكل)"),
    ("safety", "مشرفين الجودة (سلامة الغذاء)"),
    ("feedback", "قسم الفيدباك والمتابعة"),
    ("asked", "الإدارة اللي اتحددت عليها المسؤولية (الوظايف المختارة ليها في «المسؤولين والإدارات»)"),
    ("cause", "اللي بيحددوا المسؤولية والسبب الجذري (مدير ومشرفين الكول سنتر)"),
    ("talking", "الإدارات والفرع المطلوب منهم رد أو إجراء على الشكوى"),
    ("wrote", "اللي كتبوا متابعات على الشكوى من الكول سنتر"),
]


WHO_LABELS = dict(WHO)


# ── the alerts ─────────────────────────────────────────────────────────────────────────────────────────────────

ID, BRANCH_F, TYPE, CAUSE = ("رقم", "رقم الشكوى"), ("الفرع", "الفرع"), ("النوع", "نوع المشكلة"), ("السبب", "السبب")
NAME = ("الاسم", "اسم اللي عمل الخطوة")
BASIC = [ID, BRANCH_F, TYPE, CAUSE, ("الإدارة", "الإدارة المسؤولة")]

ALERTS = [
    Alert("new", "شكوى جديدة", "لما الكول سنتر يسجّل شكوى",
          "💬 شكوى جديدة على {الفرع}: {النوع} — {السبب}", BASIC, to=["department"]),
    Alert("new_capa", "شكوى مطلوب فيها إجراء تصحيحي", "شكوى جديدة من نوع «يطلب إجراء تصحيحي من الفرع»",
          "⚠️ شكوى {النوع} على {الفرع}: مطلوب إجراء تصحيحي", BASIC, to=["branch"]),
    Alert("new_safety_branch", "شكوى سلامة غذاء على الفرع", "شكوى جديدة من نوع «يروح لمشرفين الجودة»",
          "🧪 شكوى {النوع} على فرعك ({الفرع}): مشرف جودة هيتابعها", BASIC, to=["branch"]),
    Alert("new_safety", "شكوى سلامة غذاء مستنية مشرف جودة", "شكوى جديدة من نوع «يروح لمشرفين الجودة»",
          "🧪 شكوى {النوع} على {الفرع}: مستنية مشرف جودة ياخدها", BASIC, to=["safety"]),
    Alert("safety_taken", "مشرف جودة خد الشكوى", "لما مشرف جودة ياخد شكوى سلامة غذاء",
          "🧪 {الاسم} خد شكوى سلامة الغذاء رقم {رقم} ({الفرع})", [NAME, *BASIC], to=["safety"]),
    Alert("safety_saved", "قرار مشرف الجودة", "لما مشرف الجودة يحفظ إجراءه والمشكلة قائمة ولا لأ",
          "🧪 شكوى سلامة الغذاء رقم {رقم} ({الفرع}): {الإجراء} — المشكلة {الحالة}",
          [*BASIC, NAME, ("الإجراء", "إجراء مشرف الجودة"), ("الحالة", "قائمة / مش قائمة")],
          to=["department", "branch"]),
    Alert("safety_open", "المشكلة قائمة", "لما مشرف الجودة يقول إن المشكلة لسه قائمة",
          "⚠️ شكوى رقم {رقم}: المشكلة قائمة، مطلوب إجراء تصحيحي من الفرع", [*BASIC, NAME], to=["branch"]),
    Alert("capa_written", "الفرع كتب الإجراء التصحيحي", "أول مرة الفرع يكتب الإجراء التصحيحي",
          "✅ فرع {الفرع} كتب الإجراء التصحيحي لشكوى رقم {رقم}", [*BASIC, NAME], to=["department"]),
    Alert("dept_told", "المسؤولية اتحددت على إدارة", "لما الكول سنتر يحدد المسؤولية على إدارة (إنتاج، مخازن...)",
          "🎯 شكوى رقم {رقم} ({الفرع} — {النوع}): المسؤولية على {الإدارة}",
          [*BASIC, NAME, ("الملاحظة", "ملاحظة الكول سنتر للإدارة")], to=["asked"]),
    Alert("dept_asked", "المسؤولية على إدارة ومطلوب منها إجراء",
          "نفس اللي فوق، لنوع «يطلب إجراء تصحيحي من الإدارة المسؤولة» (زي سلامة الغذاء)",
          "🎯 شكوى رقم {رقم} ({الفرع} — {النوع}): المسؤولية على {الإدارة}، مطلوب إجراء تصحيحي",
          [*BASIC, NAME, ("الملاحظة", "ملاحظة الكول سنتر للإدارة")], to=["asked"]),
    Alert("dept_written", "الإدارة كتبت الإجراء التصحيحي", "أول مرة الإدارة المسؤولة تكتب إجراءها",
          "✅ {الإدارة} كتبت الإجراء التصحيحي لشكوى رقم {رقم} ({الفرع})", [*BASIC, NAME], to=["cause"]),
    Alert("dept_reply", "الإدارة ردت على الشكوى", "لما إدارة (زي الدليفري) تكتب ردها على الشكوى",
          "💬 {الإدارة} ردت على شكوى رقم {رقم} ({الفرع}): {الرد}", [*BASIC, NAME, ("الرد", "رد الإدارة")],
          to=["cause", "wrote"]),
    Alert("care_reply", "الكول سنتر كتب متابعة", "لما الكول سنتر يكتب متابعة على الشكوى (حتى بعد رد الإدارة)",
          "💬 الكول سنتر كتب متابعة على شكوى رقم {رقم} ({الفرع}): {الرد}",
          [*BASIC, NAME, ("الرد", "متابعة الكول سنتر")], to=["talking"]),
    Alert("feedback", "مستنية الفيد باك", "لما الشكوى مبقاش مستني فيها غير مكالمة العميل",
          "📞 شكوى رقم {رقم} ({الفرع}): مستنية الفيد باك", BASIC, to=["feedback"]),
    Alert("charge", "تحميل التعويض", "لما التعويض يتحمّل على حد",
          "💸 تعويض شكوى رقم {رقم} ({الفرع}) اتحمّل على: {التحميل}",
          [*BASIC, NAME, ("التحميل", "التعويض اتحمّل على")], to=["department", "branch"]),
]

PARTS = [{
    "key": "complaints", "title": "الشكاوى", "icon": "💬",
    "help": "«الإدارة المسؤولة» = الوظايف المختارة للإدارة في «المسؤولين والإدارات». كل واحد بيوصله التنبيه "
            "للفروع اللي يشوفها بس، وصاحب الخطوة نفسه مش بيوصله.",
    "view": "complaint_data.view", "edit": "complaint_data.edit", "who": WHO, "jobs": True,
    "page": "complaint_settings", "page_label": "إعدادات الشكاوى",
    "alerts": ALERTS,
}]


# the permission the people of a department / job / operations need to get the alert (the others: complaint.view)
CAPS = {"capa_written": "complaint.approve"}


def setting(code):
    """This alert as it is now: {"on", "to", "text"}."""
    return alerts.setting(f"complaints.{code}")


# ── sending ────────────────────────────────────────────────────────────────────────────────────────────────────

def _values(c, extra):
    dept = c.department_ref
    values = {"رقم": c.pk, "الفرع": c.branch, "النوع": c.type, "السبب": c.causes_text,
              "الإدارة": dept.name if dept else (c.department or "")}
    values.update(extra)
    return values


def _with_cap(cap, branch):
    """Everyone who has `cap` and sees `branch`."""
    return [u for u in _staff()
            if can(u, cap) and allowed_branches(u).filter(pk=branch.pk).exists()]


def people(c, codes, cap="complaint.view", dept=None):
    """The people behind the «who» codes for complaint `c` (each once). `dept`: the department just asked."""
    out = {}
    for code in codes or ():
        if code == "department":
            found = [u for dept in departments(c) for u in _people(dept.complaint_roles, c.branch, cap)]
        elif code == "branch":
            found = branch_people(c.branch)
        elif code == "ops":
            found = [u for u in _ops_people(c.branch) if can(u, cap)]
        elif code == "safety":
            found = safety_pool()
        elif code == "feedback":
            found = _with_cap("complaint_feedback.edit", c.branch)
        elif code == "asked":
            found = answerers(dept, c.branch) if dept else []
        elif code == "cause":
            found = _with_cap("complaint_cause.edit", c.branch)
        elif code == "talking":
            found = replies.waited_people(c)
        elif code == "wrote":
            found = [u for u in replies.care_writers(c) if can(u, cap)]
        elif code.startswith("role:") and code[5:] != OPS:
            found = _people([code[5:]], c.branch, cap)
        elif code.startswith("dept:"):   # a whole department: its jobs, as they are now
            found = _people([code], c.branch, cap)
        else:
            found = []
        for u in found:
            out.setdefault(u.pk, u)
    return list(out.values())


def recipients(code, c, dept=None):
    """Who gets this alert about `c` now (nobody when it's switched off)."""
    return people(c, alerts.who(f"complaints.{code}"), CAPS.get(code, "complaint.view"), dept)


def text_of(code, c, **extra):
    return alerts.text(f"complaints.{code}", **_values(c, extra))


def send(code, c, by=None, dept=None, **extra):
    """Send alert `code` about complaint `c` (not to `by`, who did it), if it's switched on. `dept`: the department
    it asks for an action."""
    users = recipients(code, c, dept)
    if users:
        tell(users, c, text_of(code, c, **extra), by=by)


def new_alerts(c):
    """The alerts of a new complaint, from the most general to the most specific."""
    codes = ["new"]
    if c.capa_required:
        codes.append("new_capa")
    elif c.safety:
        codes.append("new_safety_branch")
    if c.safety:
        codes.append("new_safety")
    return codes


def notify_new(c, by):
    """A new complaint: each person gets one notification, the most specific alert that reaches them."""
    from django.urls import reverse

    from ..models import Notification
    notes = {}
    for code in new_alerts(c):
        users = recipients(code, c)
        if users:
            text = text_of(code, c)[:300]
            for u in users:
                notes[u.pk] = (u, text)
    notes.pop(getattr(by, "pk", None), None)
    url = reverse("complaint_detail", args=[c.pk])
    if notes:
        Notification.objects.bulk_create(Notification(user=u, url=url, text=t) for u, t in notes.values())


def told_names(c):
    """Who was told of the new complaint, for the page after saving."""
    out = []
    for code in new_alerts(c):
        s = setting(code)
        if not s["on"]:
            continue
        for who in s["to"]:
            if who == "department":
                name = c.department
            elif who.startswith("role:"):
                name = dict(role_choices()).get(who[5:], "")
            else:
                name = {"branch": "الفرع", "ops": "مديرين التشغيل", "safety": "مشرفين الجودة",
                        "feedback": "قسم الفيدباك"}.get(who, "")
            if name and name not in out:
                out.append(name)
    return out


# imported last: replies.py sends its alerts from here
from . import replies  # noqa: E402
