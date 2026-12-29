"""The kinds of notification, and which of them each person gets on the phone.

Every notification has a kind (Notification.kind): set where it is made when its link doesn't tell (a report saved
far from the branch, a late report …), otherwise found from its link and its first sign by `guess()`. On the bell's
page («التنبيهات») each person ticks the kinds they want on the phone (Profile.push_off = the ones turned off; all
are on at first), among the kinds their permissions can bring them (`possible()`). The bell itself keeps showing everything; only the phone is spared."""

# (code, label, what it covers), in the order shown
KINDS = [
    ("approval", "📋 اعتماد التقارير", "تقرير مستني اعتمادك، اتعمد، اترفض، اتقفل"),
    ("capa", "🛠 الإجراء التصحيحي", "مطلوب منك إجراء، اترفض أو اتقبل، الاعتراض على التقييم"),
    ("critical", "🚨 البنود الحرجة", "بند حرج اتقيّم 0"),
    ("complaints", "💬 الشكاوى", "شكوى جديدة، الإجراء والفيد باك والتحميل"),
    ("reminders", "⏰ التقارير المتأخرة", "تقرير لسه متعملش في معاده"),
    ("claims", "🛠 البلاغات", "بلاغ جديد أو مستني موافقتك، رد الإدارة عليه، أو اتأخر"),
    ("bakery", "🍞 أوردرات العيش", "أوردر قرب يتقفل والفرع معملوش، والمطلوب من الفرن أو المخزن"),
    ("stockouts", "⛔ لاست المنتجات", "منتج خلص في فرع، أو اتوفر تاني"),
    ("stoppages", "⏸ توقف العمل", "فرع أو الكول سنتر وقف عن العمل، أو رجع يشتغل"),
    ("early", "📉 الإنذار المبكر", "تقييم فرع نزل أو شكاويه زادت"),
    ("absent", "💤 الحسابات الغايبة", "حد من فريقك بطّل يفتح البرنامج وعنده شغل واقف"),
    ("plan", "📅 خطة الزيارات", "اتضافلك زيارة، أو زيارة مخططة متعملتش"),
    ("location", "📍 مكان حفظ التقرير", "تقرير اتحفظ بعيد عن الفرع"),
    ("trash", "🗑 المحذوفات", "حد مسح تقرير"),
    ("periodic", "📊 التقارير الأسبوعية والشهرية", "التقرير جاهز"),
    ("guides", "🎬 فيديوهات الشرح", "تذكير بفيديو الشرح بتاع وظيفتك"),
    ("exports", "📄 تقارير PDF والإكسيل", "التقرير اللي طلبته جاهز"),
    ("security", "🔐 الحماية", "محاولات دخول مش طبيعية"),
    ("other", "🔔 باقي التنبيهات", "أي تنبيه تاني"),
]
CODES = [code for code, _, _ in KINDS]

# a link's start → its kind (the first that matches)
_BY_URL = [("/guides/", "guides"), ("/bakery/", "bakery"), ("/stockouts/", "stockouts"), ("/stoppages/", "stoppages"), ("/early/", "early"), ("/claims/", "claims"), ("/complaints/", "complaints"), ("/critical/", "critical"), ("/plan/", "plan"), ("/trash/", "trash"),
           ("/weekly/", "periodic"), ("/exports/", "exports"), ("/monthly/", "periodic"), ("/settings/security/", "security")]


def guess(url, text):
    """The kind of a notification made without one, from its link (and the sign it starts with)."""
    url, text = url or "", text or ""
    for sign, kind in (("📍", "location"), ("🚨", "critical"), ("⏰", "reminders"), ("📅", "plan")):
        if text.startswith(sign):
            return kind
    for start, kind in _BY_URL:
        if url.startswith(start):
            return kind
    if url.startswith("/evaluations/"):
        return "capa" if url.rstrip("/").endswith("/capa") else "approval"
    return "other"


def phone_off(user_ids):
    """{user id: set of the kinds they turned off on the phone}, for these users."""
    from .models import Profile
    return {uid: set(off or []) for uid, off in Profile.objects.filter(user_id__in=user_ids)
            .values_list("user_id", "push_off")}


def possible(user):
    """The kinds this person may get at all, by their permissions and place in the chart (the others aren't
    offered: they would never come)."""
    from .permissions import (
        _sees_digests,
        _sees_monthly,
        caps_of,
        descendants,
        report_choices,
        role_of,
    )
    role, caps = role_of(user), caps_of(user)
    if role == "admin":
        return set(CODES)
    team = bool(role and descendants(role))   # managers hear of their team's deletions, late reports …
    reports = any(c.startswith("report.") for c in caps) or team
    ok = {"other", "guides"}
    if reports:
        ok |= {"approval", "capa", "critical"}
    if any(c.startswith("complaint") and not c.startswith("complaint_data") for c in caps):
        ok.add("complaints")
    if report_choices(user) or "due_watch.view" in caps:
        ok.add("reminders")
    if "plan.view" in caps:
        ok.add("plan")
    if "claim.view" in caps:
        ok.add("claims")
    if caps & {"bread_make.view", "bread_store.view", "bread_order.edit"}:
        ok.add("bakery")
    if "stockout.view" in caps or "stockout_bar.view" in caps:
        ok.add("stockouts")
    if "stoppage.view" in caps or "stoppage_centre.view" in caps:
        ok.add("stoppages")
    if "early.view" in caps:
        ok.add("early")
    if "geo.view" in caps:
        ok.add("location")
    if "trash.view" in caps or team:
        ok.add("trash")
    if team:
        ok.add("absent")
    if _sees_digests(user) or _sees_monthly(user):
        ok.add("periodic")
    if "export.view" in caps:
        ok.add("exports")
    return ok


def choices(user):
    """The rows of «إشعارات الموبايل» this person is offered: [{code, label, help, on}]."""
    off = set(getattr(getattr(user, "profile", None), "push_off", None) or [])
    ok = possible(user)
    return [{"code": c, "label": label, "help": help_, "on": c not in off} for c, label, help_ in KINDS if c in ok]


def save_choices(user, ticked):
    """Keep what's ticked on and turn off the rest of what was offered; a kind not offered (no permission for it
    now) keeps its earlier choice, so it is as it was if the permission comes back."""
    from .models import Profile
    offered = possible(user)
    before = set(getattr(getattr(user, "profile", None), "push_off", None) or [])
    off = [c for c in CODES if (c not in set(ticked) if c in offered else c in before)]
    # an account without a profile (a system admin made from the command line) gets one, with no other change
    # (a superuser is a system admin whatever the profile says; anyone else gets no job)
    profile, _ = Profile.objects.get_or_create(user=user, defaults={"role": "admin" if user.is_superuser else ""})
    profile.push_off = off
    profile.save(update_fields=["push_off"])
    return off
