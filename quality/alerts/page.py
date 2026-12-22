"""The alerts' settings: the cards shown inside each part's own settings page (`part_context`, used by the
{% part_alerts %} tag), the page «الإعدادات › التنبيهات» with every part, and saving one alert."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme

from .people import job_choices
from .registry import alert, may, part, parts
from .store import reset, save, setting

MAX_TEXT = 250   # a notification keeps 300 characters, and the fields filled in make the text longer


def part_context(user, key):
    """What the cards of part `key` show to `user` (None when they may not see them)."""
    p = part(key)
    if p is None or not may(user, p["view"]):
        return None
    choices = list(p["who"]) + (job_choices() if p.get("jobs") else [])
    own = p["own"]() if p.get("own") else None
    rows = []
    for a in p["alerts"]:
        s = setting(a.key)
        changed = s["on"] is not True or s["text"] != a.text or (a.to is not None and s["to"] != a.to)
        by_report = own is not None and a.to is not None
        reports = own.rows(a.code) if by_report else []
        rows.append({"a": a, "on": s["on"], "to": s["to"] or [], "text": s["text"], "changed": changed or bool(reports),
                     "reports": reports, "other_reports": own.others(a.code) if by_report else []})
    return {"part": p, "rows": rows, "choices": choices, "edit": may(user, p["edit"])}


def alert_settings(request):
    """«الإعدادات › التنبيهات»: every part's alerts, one tab per part the person may see."""
    shown = [p for p in parts() if may(request.user, p["view"])]
    if not shown:
        raise PermissionDenied
    key = request.GET.get("part")
    current = next((p for p in shown if p["key"] == key), shown[0])
    return render(request, "quality/alerts/page.html", {"parts": shown, "current": current})


def alert_save(request):
    """Save one alert (button «save») or put it back as it was at first («reset»), then go back to the page it was
    changed on."""
    if request.method != "POST":
        raise PermissionDenied
    P = request.POST
    key = P.get("key", "")
    try:
        a = alert(key)
    except KeyError:
        raise PermissionDenied
    p = part(key.partition(".")[0])
    if not may(request.user, p["edit"]):
        raise PermissionDenied
    back = P.get("next", "")
    if not url_has_allowed_host_and_scheme(back, {request.get_host()}):
        back = "/"
    back = back.split("#")[0] + f"#al-{a.key.replace('.', '-')}"
    own = p["own"]() if p.get("own") and a.to is not None else None
    if P.get("action") == "reset":
        reset(key)
        if own:
            own.reset(a.code)
        messages.success(request, f"تنبيه «{a.name}» رجع زي الأول.")
        return redirect(back)
    text = " ".join(P.get("text", "").split()) or a.text   # one line, like every notification
    if len(text) > MAX_TEXT:
        messages.error(request, f"نص التنبيه أطول من {MAX_TEXT} حرف.")
        return redirect(back)
    valid = {code for code, _ in p["who"]} | ({c for c, _ in job_choices()} if p.get("jobs") else set())
    to = [c for c in P.getlist("to") if c in valid]
    on = bool(P.get("on"))
    save(key, on, to, text)
    if own:
        own.save(a.code, P, valid, to)
    if on and a.to is not None and not to and not a.who:
        messages.warning(request, f"اتحفظ تنبيه «{a.name}»، بس مفيش حد مختار يوصله.")
    else:
        messages.success(request, f"اتحفظ تنبيه «{a.name}».")
    return redirect(back)
