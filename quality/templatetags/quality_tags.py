from django import template

register = template.Library()


@register.filter
def get(mapping, key):
    try:
        return mapping.get(key)
    except AttributeError:
        return None


@register.filter
def css_text(value):
    """Text for a quoted string inside <style>: every character that could end the string or the tag is written as
    its CSS code, so a name someone typed stays a name."""
    from django.utils.safestring import mark_safe
    return mark_safe("".join(c if c.isalnum() or c in " ._-–—·:،" else f"\\{ord(c):x} " for c in str(value)))


@register.filter
def grade(pct):
    """good / mid / bad, by the grades in «الإعدادات العامة»."""
    from ..general import grade as grade_of
    try:
        p = float(pct)
    except (TypeError, ValueError):
        return "bad"
    return grade_of(p)


@register.filter
def ontime_grade(pct):
    """good / mid / bad of a share sent in time, by its limits in «الإعدادات العامة»."""
    from ..general import ontime_grade as grade_of
    return grade_of(pct)


@register.filter
def hour_name(hour):
    """20 -> «8 م»."""
    from ..complaints.hours import hour_name as name_of
    return name_of(hour)


@register.filter
def initial(value):
    s = str(value).strip()
    for prefix in ("فرع ", "ال"):
        if s.startswith(prefix) and len(s) > len(prefix):
            s = s[len(prefix):]
    return s[:1]


@register.filter
def getfield(form, name):
    return form[name]


@register.filter
def role_label(role):
    from ..permissions import role_name
    return role_name(role) if role else ""


@register.filter
def sum_len(reports, key):
    """Total size of report['s'][key] lists across branch reports."""
    return sum(len(r["s"][key]) for r in reports)


@register.filter
def signed(value):
    """+3.5 / -2.0 / 0 (for change since the previous period)."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return ""
    if abs(v) < 0.05:
        return "0"
    return f"{v:+.1f}"


@register.simple_tag
def asset(name):
    """Versioned URL of an app file (the same version the service worker keeps on the phone)."""
    from ..pwa import asset_url
    return asset_url(name)


@register.simple_tag
def motion_on():
    """Whether the interface moves («حركة الواجهة» in «الإعدادات العامة»)."""
    from ..general import current
    return current().motion


@register.simple_tag(takes_context=True)
def passkeys_offered(context):
    """Whether signing in with a finger or a face is there, on the address this page was opened from."""
    from ..passkeys import offered
    request = context.get("request")
    return request is not None and offered(request)


@register.simple_tag(takes_context=True)
def undo_offer(context):
    """The «تراجع» waiting to be shown to this person (quality/undo.py), or None."""
    from ..undo import offer
    request = context.get("request")
    return offer(request) if request is not None and hasattr(request, "session") else None


@register.simple_tag
def export_background():
    """Whether the PDF / Excel buttons ask for the report in the background (a setting of «الإعدادات العامة»):
    the buttons then carry data-export, which exports.js picks up."""
    from ..general import current
    return current().export_background


@register.filter
def tone(rating, top=2):
    """Colour class number (0 bad / 1 partial / 2 full) of a rating on a report whose top rating is `top`."""
    from ..models import tone as _tone
    try:
        return _tone(int(rating), int(top or 2))
    except (TypeError, ValueError):
        return ""


@register.filter
def bytes_ar(n):
    """12.3 جيجا / 450 ميجا / 80 كيلو (server resources page)."""
    if n is None or n == "":
        return "—"
    n = float(n)
    for size, unit in ((1024 ** 4, "تيرا"), (1024 ** 3, "جيجا"), (1024 ** 2, "ميجا"), (1024, "كيلو")):
        if n >= size:
            v = n / size
            return f"{v:.1f} {unit}" if v < 100 else f"{v:.0f} {unit}"
    return f"{n:.0f} بايت"


@register.filter
def duration_ar(td):
    """3 يوم و 4 ساعة / 5 ساعة و 12 دقيقة."""
    if not td:
        return "—"
    s = int(td.total_seconds())
    d, h, m = s // 86400, s % 86400 // 3600, s % 3600 // 60
    if d:
        return f"{d} يوم و {h} ساعة"
    return f"{h} ساعة و {m} دقيقة" if h else f"{m} دقيقة"


@register.filter
def phone_for(phone, show):
    """A customer's number, or stars for whoever lacks «complaint_phone.view»: {{ c.phone|phone_for:show_phone }}."""
    from ..complaints.phone import shown
    return shown(phone, show)
