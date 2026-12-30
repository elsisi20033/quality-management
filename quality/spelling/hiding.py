"""Before a text leaves the app, the customer's and the driver's names and any long number (a phone, an order) are
replaced by codes («N1»), and put back when the answer comes. A name nobody typed in its own box can't be known here."""
import re

LONG_NUMBER = re.compile(r"[\d٠-٩][\d٠-٩ \-]{4,}[\d٠-٩]")
CODE = re.compile(r"N\d+N")


def _name_words(names):
    """Each name whole, then its words of 3 letters or more, the longest first."""
    found = set()
    for name in names:
        name = " ".join((name or "").split())
        if len(name) >= 3:
            found.update([name, *(w for w in name.split() if len(w) >= 3)])
    return sorted(found, key=len, reverse=True)


def hide(text, names):
    """(the text with codes, {code: what it stands for})."""
    back = {}

    def code(found):
        key = f"N{len(back) + 1}N"
        back[key] = found
        return key

    text = LONG_NUMBER.sub(lambda m: code(m.group()), text)
    for name in _name_words(names):
        # «لمحمد» and «ولمحمد» are the name too: the letters before it stay
        text = re.sub(rf"(?<!\w)([وف]?[بلك]?)({re.escape(name)})(?!\w)", lambda m: m.group(1) + code(m.group(2)), text)
    return text, back


def show(text, back):
    """The codes in `text` replaced by what they stand for."""
    return CODE.sub(lambda m: back.get(m.group(), m.group()), text)
