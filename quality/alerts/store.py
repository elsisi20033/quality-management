"""An alert's settings (switched on, who gets it, its text) and filling in its text before it's sent."""
from .registry import alert


def setting(key):
    """This alert as it is now: {"on", "to", "text"} (its default where nothing was changed)."""
    from ..models import AlertSetting
    a = alert(key)
    row = AlertSetting.objects.filter(key=key).first()
    if row is None:
        return {"on": True, "to": a.to, "text": a.text}
    return {"on": row.on, "to": a.to if row.to is None or a.to is None else row.to, "text": row.text or a.text}


def is_on(key):
    return setting(key)["on"]


def who(key):
    """The codes of the people this alert goes to ([] when it's switched off)."""
    s = setting(key)
    return list(s["to"] or []) if s["on"] else []


def fill(template, values):
    """Put each field's value in its place in the text ({الفرع} → the branch). An unknown field stays as written."""
    for field, value in values.items():
        template = template.replace("{" + field + "}", str(value))
    return template


def text(key, **values):
    """The text to send for this alert with its fields filled in, or "" when it's switched off."""
    s = setting(key)
    return fill(s["text"], values) if s["on"] else ""


def save(key, on, to, text_):
    """Keep what was chosen for this alert (`to` is ignored when who gets it is fixed)."""
    from ..models import AlertSetting
    a = alert(key)
    AlertSetting.objects.update_or_create(key=key, defaults={
        "on": on, "to": None if a.to is None else list(to), "text": "" if text_ == a.text else text_})


def reset(key):
    from ..models import AlertSetting
    AlertSetting.objects.filter(key=key).delete()
