"""Recording and editing a complaint, and looking up a customer's earlier complaints by phone."""
import datetime
from decimal import Decimal

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q, Sum
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from ..general import current as general
from ..images import InvalidImage, shrink
from ..models import CARE_CENTRE, EMPLOYEE_PAYERS, Branch, Complaint, ComplaintPhoto, ComplaintResponsible, ComplaintVideo
from ..permissions import allowed_branches, can, require
from ..spelling import keep_typed
from .common import (
    PHONE_RE,
    _date,
    _money,
    _time,
    clean_phone,
    flagged,
    form_branches,
    locked,
    may_change,
    options,
    order_no_channels,
    scoped,
    tree,
)
from .followup import log, ready_for_feedback
from . import agent_charge, driver_charge, responsibility
from .message import _plain
from .phone import HIDDEN, sees_phone
from .videos import InvalidVideo, check as check_video
from .tabs import tabs_context
from .alerts import notify_new

# ── the form ───────────────────────────────────────────────────────────────────────────────────────────────────

FIELDS = ("phone", "customer", "branch", "channel", "order_no", "order_time", "complaint_time", "type", "cause",
          "responsible", "driver", "details", "action", "reply", "compensated", "comp_type", "comp_cost",
          "notes", "date", "charge", "charge_driver", "driver_reason", "driver_asked_by",
          "charge_agent", "agent_code", "agent_reason", "agent_asked_by",
          "typed_details", "typed_notes")   # as typed before a spelling correction (quality/spelling/)


def _extras(post, key, allowed, main):
    """The other causes / responsibles ticked beside the main one: only allowed names, each once, not the main."""
    out = []
    for name in post.getlist(key):
        name = name.strip()
        if name in allowed and name != main and name not in out:
            out.append(name)
    return out


def _too_many(t, causes, resps):
    """The error for more causes / responsibles than the problem type allows (its settings), or None."""
    if len(causes) + 1 > t["max_causes"]:
        return f"أقصى عدد أسباب لـ«{t['name']}» هو {t['max_causes']}."
    if len(resps) + 1 > t["max_resps"]:
        return f"أقصى عدد متسببين لـ«{t['name']}» هو {t['max_resps']}."
    return None


def _order_no_missing(d, c, channels):
    """Is the order number missing (or written without any digit) for an order channel that needs it? A complaint
    saved without one, before it was needed, can still be edited without it."""
    if d["channel"] not in channels or any(x.isdigit() for x in d["order_no"]):
        return False
    return c is None or bool(c.order_no)


def default_channel():
    """The order channel a new complaint starts on: the first active one ticked «الافتراضي» in «طرق الطلب»."""
    from ..models import ComplaintOption
    first = ComplaintOption.objects.filter(kind="channel", active=True, flag=True).order_by("order", "id").first()
    return first.name if first else ""


def _initial(c):
    if c is None:
        now = timezone.localtime()
        return {"date": now.date().isoformat(), "complaint_time": now.strftime("%H:%M"), "compensated": "",
                "channel": default_channel(), "charge": "dept", "warning": False}
    return {"phone": c.phone, "customer": c.customer, "branch": str(c.branch_id), "channel": c.channel,
            "order_no": c.order_no, "order_time": c.order_time.strftime("%H:%M") if c.order_time else "",
            "complaint_time": c.complaint_time.strftime("%H:%M") if c.complaint_time else "", "type": c.type,
            "cause": c.cause, "responsible": c.responsible, "extra_causes": list(c.extra_causes or []),
            "extra_responsibles": list(c.extra_responsibles or []), "driver": c.driver, "details": c.details,
            "action": c.action, "reply": c.reply, "compensated": "1" if c.compensated else "0",
            "comp_type": c.comp_type, "comp_cost": _plain(c.comp_cost) if c.compensated else "",
            "notes": c.notes, "date": c.date.isoformat(),
            "charge": "care" if c.charge_to == "care" else "dept", "warning": c.warning}


class ChangedMeanwhile(Exception):
    """Somebody changed the complaint after this person opened its form. `now`: the complaint as it is."""

    def __init__(self, now):
        super().__init__("changed meanwhile")
        self.now = now


def _fingerprint(c):
    """A short code of what the form shows of `c`: another code = one of these fields changed."""
    return salted_hmac("complaint form", f"{sorted(_initial(c).items())}|{c.charge_to}").hexdigest()


def _as_seen(c, seen):
    """Complaint `c` read again and locked, for writing the form on it: what other pages saved on it (the feedback, the
    root cause …) stays. ChangedMeanwhile when the form's own fields aren't what the person saw (`seen`)."""
    now = locked(c.pk)
    if seen and not constant_time_compare(seen, _fingerprint(now)):
        raise ChangedMeanwhile(now)
    return now


@require("complaint.edit")
def complaint_form(request, pk=None):
    c = get_object_or_404(scoped(request.user), pk=pk) if pk else None
    if c is not None and not may_change(request.user, c):
        raise PermissionDenied
    branches = form_branches(request.user)
    if c is not None:
        branches = branches | Branch.objects.filter(pk=c.branch_id)
    types = tree(c)
    by_type = {t["name"]: t for t in types}
    lists = {k: options(k, getattr(c, f, "") if c else "") for k, f in
             (("channel", "channel"), ("action", "action"), ("reply", "reply"), ("comp", "comp_type"))}
    needs_comp, has_cost, needs_order_no = flagged("reply"), flagged("comp"), order_no_channels()
    errors, d = [], _initial(c)
    wrong = lambda field, text: errors.append({"text": text, "field": field})   # `field`: the input it is about
    # editing someone else's complaint without «complaint_phone.view»: the number stays as it is and shows as stars
    keep_phone = c is not None and not sees_phone(request.user)
    # «يتحمّل على» and «تنبيه»: set when recording; changed later only by the call-centre manager and supervisors.
    # One already put on a branch or an employee is changed from the complaint's page.
    may_charge = (c is None or can(request.user, "complaint_charge.edit")) and not (c and c.charge_to in ("branch", *EMPLOYEE_PAYERS))
    # sent by the page's script (online, or saved on the phone with no connection and uploaded later): JSON back
    as_json = request.headers.get("X-Entry-Sync") == "1"
    offline = request.POST.get("offline") == "1"
    client_id = (request.POST.get("client_id") or "")[:64] if c is None else ""
    if request.method == "POST" and client_id:
        done = Complaint.objects.filter(client_id=client_id, created_by=request.user).first()
        if done:   # already saved (the answer got lost on a weak connection): not twice
            return JsonResponse({"ok": True, "id": done.pk, "duplicate": True,
                                 "url": reverse("complaint_detail", args=[done.pk])})
    if request.method == "POST":
        P = request.POST
        d = {k: P.get(k, "").strip() for k in FIELDS}
        d["phone"] = c.phone if keep_phone else clean_phone(d["phone"])
        d["warning"] = bool(P.get("warning"))
        d["charge"] = d["charge"] or "dept"   # not sent (an older page on a phone): the department's cost centre
        branch = branches.filter(pk=d["branch"]).first() if d["branch"].isdigit() else None
        t = by_type.get(d["type"])
        resp = next((r for r in t["resps"] if r["name"] == d["responsible"]), None) if t else None
        d["extra_causes"] = _extras(P, "extra_cause", t["causes"], d["cause"]) if t else []
        d["extra_responsibles"] = _extras(P, "extra_responsible", [r["name"] for r in t["resps"]],
                                          d["responsible"]) if t else []
        # the driver's name is asked when any of the chosen responsibles asks for it
        chosen = [r for r in t["resps"] if r["name"] in [d["responsible"], *d["extra_responsibles"]]] if t else []
        order_time, complaint_time = _time(d["order_time"]), _time(d["complaint_time"])
        date = _date(d["date"]) if c is not None else timezone.localdate()
        if c is None and offline:   # recorded on the phone with no connection: the day it was recorded (a week back)
            day = _date(d["date"])
            if day and timezone.localdate() - datetime.timedelta(days=7) <= day <= timezone.localdate():
                date = day
        comp = d["compensated"] == "1"
        cost = _money(d["comp_cost"]) if comp else Decimal("0")
        uploads = request.FILES.getlist("photos")
        remove = {int(x) for x in P.getlist("remove_photo") if x.isdigit()}
        kept = c.photos.exclude(pk__in=remove).count() if c else 0
        videos = request.FILES.getlist("videos")
        remove_videos = {int(x) for x in P.getlist("remove_video") if x.isdigit()}
        kept_videos = c.videos.exclude(pk__in=remove_videos).count() if c else 0
        if not keep_phone and not PHONE_RE.match(d["phone"]):
            wrong("phone", "رقم العميل مش صح: موبايل 11 رقم يبدأ بـ 01، أو أرضي بكود المحافظة (زي 050).")
        if c is None and not d["customer"]:   # old (imported) complaints may have none
            wrong("customer", "اكتب اسم العميل.")
        if not branch:
            wrong("branch", "اختار الفرع.")
        if d["channel"] not in lists["channel"]:
            wrong("channel", "اختار طريقة الطلب.")
        if _order_no_missing(d, c, needs_order_no):
            wrong("order_no", f"اكتب رقم الأوردر: مطلوب مع طلبات «{d['channel']}».")
        if not date or date > timezone.localdate():
            wrong("date", "التاريخ مش صح.")
        if order_time is False or complaint_time is False:
            wrong("order_time" if order_time is False else "complaint_time", "الوقت مش صح.")
        if not t:
            wrong("type", "اختار نوع المشكلة.")
        else:
            if d["cause"] not in t["causes"]:
                wrong("cause", "اختار السبب الأولي.")
            if not resp:
                wrong("responsible", "اختار المسؤول.")
            too_many = _too_many(t, d["extra_causes"], d["extra_responsibles"])
            if too_many:
                wrong("cause", too_many)
        if not d["details"]:
            wrong("details", "اكتب تفاصيل الشكوى.")
        if d["action"] not in lists["action"]:
            wrong("action", "اختار الإجراء المتخذ.")
        if d["reply"] not in lists["reply"]:
            wrong("reply", "اختار رد العميل.")
        if d["compensated"] not in ("0", "1"):
            wrong("compensated", "حدد تم تعويض العميل ولا لأ.")
        elif d["reply"] in needs_comp and not comp:
            wrong("compensated", f"رد العميل «{d['reply']}» معناه إنه اتعوّض: علّم «تم التعويض = نعم».")
        if comp:
            if d["comp_type"] not in lists["comp"]:
                wrong("comp_type", "اختار نوع التعويض.")
            elif d["comp_type"] in has_cost and not (cost and cost > 0):
                wrong("comp_cost", "اكتب تكلفة التعويض بالجنيه (أكبر من صفر).")
            if cost is None:
                wrong("comp_cost", "تكلفة التعويض لازم تكون رقم.")
        if d["charge"] in EMPLOYEE_PAYERS and not comp:   # nothing for him to pay
            d["charge"] = "dept"
        pays = {}   # the employee who pays it himself, the reason and who asked
        if may_charge and d["charge"] not in ("dept", "care", *EMPLOYEE_PAYERS):
            wrong("charge", "اختار التعويض يتحمّل على مين.")
        elif may_charge and d["charge"] == "driver":
            if not any(r["driver"] for r in chosen):
                wrong("charge", "التحميل على موظف الدليفري لما يكون المسؤول من الدليفري بس.")
            elif branch:
                pays, mistakes = driver_charge.typed(P, branch)
                for field, text in mistakes:
                    wrong(field, text)
        elif may_charge and d["charge"] == "agent":
            if not any(r["agent"] for r in chosen):
                wrong("charge", "التحميل على موظف الكول سنتر لما يكون المسؤول الكول سنتر بس.")
            else:
                pays, mistakes = agent_charge.typed(P)
                for field, text in mistakes:
                    wrong(field, text)
        most = general().photos_complaint
        if kept + len(uploads) > most:
            wrong("photos", f"أقصى عدد صور {most}.")
        most_videos = general().videos_complaint
        if videos and kept_videos + len(videos) > most_videos:
            wrong("videos", f"أقصى عدد فيديوهات {most_videos}." if most_videos else "رفع الفيديو مقفول من الإعدادات.")
        video_kinds = []   # the kind of each video (mp4 / mov …), in the same order
        if not errors:
            for f in videos:
                try:
                    video_kinds.append(check_video(f))
                except InvalidVideo as e:
                    wrong("videos", f"«{f.name}»: {e}")
        shrunk = []
        if not errors:
            for f in uploads:
                try:
                    shrunk.append(shrink(f))
                except InvalidImage as e:
                    wrong("photos", f"«{f.name}»: {e}")
        if not errors:
            dept = ComplaintResponsible.objects.filter(name=resp["name"]).select_related("department").first()
            dept = dept.department if dept else None
            is_new = c is None
            try:
                with transaction.atomic():
                    obj = _as_seen(c, P.get("seen")) if c else Complaint(created_by=request.user, client_id=client_id)
                    obj.date, obj.branch, obj.phone, obj.customer = date, branch, d["phone"], d["customer"][:120]
                    obj.channel, obj.order_no = d["channel"], d["order_no"][:50]
                    obj.order_time, obj.complaint_time = order_time, complaint_time
                    type_changed = obj.type != t["name"]
                    obj.type, obj.cause, obj.responsible = t["name"], d["cause"], resp["name"]
                    obj.extra_causes, obj.extra_responsibles = d["extra_causes"], d["extra_responsibles"]
                    was_care = obj.department == CARE_CENTRE
                    if is_new or obj.department_ref_id != getattr(dept, "pk", None) or not obj.department:
                        obj.department_ref, obj.department = dept, dept.name if dept else ""
                    obj.driver = d["driver"][:120] if any(r["driver"] for r in chosen) else ""
                    obj.details, obj.action, obj.reply = d["details"], d["action"], d["reply"]
                    obj.compensated = comp
                    obj.comp_type = d["comp_type"] if comp else ""
                    obj.comp_cost = (cost or 0) if comp and d["comp_type"] in has_cost else 0
                    obj.notes = d["notes"]
                    for field in ("details", "notes"):
                        obj.typed = keep_typed(obj.typed, field, d["typed_" + field], d[field])
                    old_charge = (obj.charge_to, obj.warning)
                    if may_charge:
                        obj.charge_to, obj.warning = d["charge"], d["warning"]
                        # «مش قادرين نتأكد منها» = customer satisfaction pays
                        obj.verified = "no" if d["charge"] == "care" else ("" if obj.verified == "no" else obj.verified)
                        if pays:
                            obj.charge_by, obj.charge_at = request.user, timezone.now()
                            for field, value in pays.items():
                                setattr(obj, field, value)
                    elif was_care and obj.department != CARE_CENTRE and obj.charge_to == "care":
                        obj.charge_to, obj.verified = "dept", ""   # it was only for its department, now corrected
                    obj.settle_charge()
                    if is_new or type_changed:
                        obj.capa_required = t["capa"]
                        obj.safety = t["safety"]
                        obj.root_required = t["root"]
                        obj.dept_action_required = t["dept_action"]
                    obj.updated_by = request.user
                    obj.save()
                    for photo in obj.photos.filter(pk__in=remove):
                        photo.delete()
                    for content, original in shrunk:
                        ComplaintPhoto.objects.create(complaint=obj, image=content, size_bytes=content.size,
                                                      original_bytes=original)
                    for video in obj.videos.filter(pk__in=remove_videos):
                        video.delete()
                    for f, kind in zip(videos, video_kinds):
                        ComplaintVideo.objects.create(complaint=obj, file=f, kind=kind, size_bytes=f.size)
                    obj.refresh_documented()   # «موثقة» = it has photos or videos
                    if pays or (not is_new and old_charge != (obj.charge_to, obj.warning)):
                        log(obj, request.user, f"التعويض يتحمّل على: {obj.charge_label}"
                            + (f" — السبب: {obj.charge_reason}" if pays else "")
                            + (f" — بطلب من: {obj.charge_asked_by}" if pays and obj.charge_asked_by else "")
                            + (" · الشكوى تنبيه" if obj.warning else ""))
            except ChangedMeanwhile as e:
                c = e.now
                wrong("", "حد عدّل الشكوى دي بعد ما فتحتها، فماتحفظش حاجة. افتحها في صفحة تانية وشوف اللي اتغيّر، "
                          "ولو اللي كاتبه هنا هو الصح احفظ تاني (والصور الجديدة اختارها تاني).")
            else:
                if is_new:
                    notify_new(obj, request.user)
                    if can(request.user, responsibility.CAP):
                        responsibility.save(request, obj)
                    ready_for_feedback(obj, request.user)
                    url = reverse("complaint_detail", args=[obj.pk]) + "?new=1"
                    # the page after saving says it (no notice on top as well)
                    if as_json:
                        return JsonResponse({"ok": True, "id": obj.pk, "url": url})
                    return redirect(url)
                messages.success(request, "اتعدّلت الشكوى.")
                return redirect("complaint_detail", pk=obj.pk)
    if as_json and errors:
        return JsonResponse({"errors": [e["text"] for e in errors], "fields": errors}, status=422)
    if keep_phone:
        d["phone"] = HIDDEN
    return render(request, "quality/complaints/form.html", {
        **(tabs_context(request.user, "entry") if c is None else {}),   # a new one: beside the reports
        "c": c, "d": d, "errors": errors, "branches": branches, "types": types, "lists": lists,
        # which channels make the order number a must; not for a saved one that never had it
        "needs_order_no": sorted(needs_order_no) if c is None or c.order_no else [],
        "needs_comp": sorted(needs_comp), "has_cost": sorted(has_cost), "max_photos": general().photos_complaint,
        "max_videos": general().videos_complaint, "video_mb": general().video_mb,
        "seen": _fingerprint(c) if c else "",   # to know at saving if somebody changed it meanwhile
        "today": timezone.localdate(), "may_charge": may_charge, "keep_phone": keep_phone,
        # the names for «موظف الدليفري», by branch
        "delivery": driver_charge.lists(list(branches)) if may_charge else {},
        "call_centre": agent_charge.lists() if may_charge else {},   # the same for «موظف الكول سنتر»
        "care_centre": CARE_CENTRE, "care_first": bool(c and c.department == CARE_CENTRE),
        # a saved one: from its page
        **(responsibility.form_context(request.user) if c is None else {}),
    })


@require("complaint.edit")
def lookup(request):
    """The customer's earlier complaints on this person's branches, for the form: {count, name, last, cost} and the
    branch and order channel of the last one (the form starts on them)."""
    phone = clean_phone(request.GET.get("phone"))
    if not PHONE_RE.match(phone):
        return JsonResponse({"count": 0})
    qs = Complaint.objects.filter(Q(branch__in=allowed_branches(request.user)) | Q(created_by=request.user),
                                  phone=phone)
    skip = request.GET.get("skip", "")
    if skip.isdigit():
        qs = qs.exclude(pk=int(skip))
    last = qs.select_related("branch").order_by("-date", "-id").first()
    if not last:
        return JsonResponse({"count": 0})
    named = qs.exclude(customer="").order_by("-date", "-id").values_list("customer", flat=True).first() or ""
    return JsonResponse({"count": qs.count(), "name": named, "branch": last.branch_id, "channel": last.channel,
                         "last": f"{last.date:%d/%m/%Y} — {last.type} ({last.branch})",
                         "cost": _plain(qs.aggregate(s=Sum("comp_cost"))["s"] or 0)})
