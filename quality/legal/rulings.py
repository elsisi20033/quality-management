"""A ruling on the form. Each degree has its text, an ending with no penalty (البراءة …) or the penalties that were
ticked, each with its amount and unit. The names of its inputs start with the degree: «first_value_3» is the amount of
penalty 3 in the first degree."""
import re
from decimal import Decimal, InvalidOperation

from ..models import LegalCase, LegalEnding, LegalPenalty

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٬", "01234567890123456789.,")
_THOUSANDS = re.compile(r",(?=\d{3}(?!\d))")   # the comma of «5,000», not the one of «1,5»
MOST = Decimal("1000000000000")


def amount(text):
    """A number bigger than zero as plain text («٥٬٠٠٠» gives «5000»), or "" when it isn't one."""
    text = _THOUSANDS.sub("", (text or "").strip().translate(_DIGITS)).replace(",", ".")
    try:
        number = Decimal(text)
    except InvalidOperation:
        return ""
    if not number.is_finite() or not 0 < number < MOST:
        return ""
    return format(round(number, 2).normalize(), "f")


def _penalties(saved):
    """The penalties offered: (key, name, units, may it be open). One this record already has stays offered after it was
    stopped, renamed or deleted in the settings."""
    out = [{"key": str(p.pk), "name": p.name, "units": p.unit_list, "may_be_open": p.may_be_open}
           for p in LegalPenalty.objects.filter(active=True)]
    names = [p["name"] for p in out]
    for number, old in enumerate(saved):
        if old["name"] not in names:
            out.append({"key": f"old{number}", "name": old["name"], "units": [old["unit"]] if old["unit"] else [],
                        "may_be_open": old["open"]})
        elif old["unit"] and old["unit"] not in out[names.index(old["name"])]["units"]:
            out[names.index(old["name"])]["units"].append(old["unit"])
    return out


def fields(case, degree, title, data=None):
    """One degree as the form draws it. `data`: what was sent (None: what `case` has saved)."""
    saved = getattr(case, f"{degree}_penalties") if case else []
    saved_ending = getattr(case, f"{degree}_ending") if case else ""
    endings = list(LegalEnding.objects.filter(active=True).values_list("name", flat=True))
    if saved_ending and saved_ending not in endings:
        endings.append(saved_ending)
    penalties = _penalties(saved)
    if data is None:
        text, ending = getattr(case, f"{degree}_text") if case else "", saved_ending
        have = {p["name"]: p for p in saved}
        for p in penalties:
            mine = have.get(p["name"])
            p.update(on=mine is not None, value=mine["value"] if mine else "", unit=mine["unit"] if mine else "",
                     open=bool(mine and mine["open"]))
    else:
        text, ending = data.get(f"{degree}_text", "").strip(), data.get(f"{degree}_ending", "")
        ticked = data.getlist(f"{degree}_penalty")
        for p in penalties:
            key = p["key"]
            p.update(on=key in ticked, value=data.get(f"{degree}_value_{key}", "").strip(),
                     unit=data.get(f"{degree}_unit_{key}", ""),
                     open=p["may_be_open"] and data.get(f"{degree}_open_{key}") == "1")
    return {"degree": degree, "title": title, "text": text, "ending": ending if ending in endings else "",
            "endings": endings, "penalties": penalties}


def both(case, data=None):
    return [fields(case, degree, title, data) for degree, title in LegalCase.DEGREES]


def read(ruling, wrong):
    """What to save of a ruling that was sent: (text, ending, penalties). `wrong(field, text)` is told what is missing.
    A ruling that ended with no penalty keeps none, whatever was sent with it."""
    if ruling["ending"]:
        return ruling["text"], ruling["ending"], []
    out = []
    for p in ruling["penalties"]:
        if not p["on"]:
            continue
        value = "" if p["open"] else amount(p["value"])
        if not value and not p["open"]:
            wrong(f"{ruling['degree']}_value_{p['key']}", f"{ruling['title']}: اكتب قيمة «{p['name']}» (رقم أكبر من صفر).")
        unit = p["unit"] if p["unit"] in p["units"] else (p["units"][0] if p["units"] else "")
        out.append({"name": p["name"], "value": value, "unit": "" if p["open"] else unit, "open": p["open"]})
    return ruling["text"], "", out
