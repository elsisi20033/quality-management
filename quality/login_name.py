"""The sign-in name typed on the login page, tidied before the password is checked.

New staff often type their sign-in name the way the phone's keyboard gives it: «Ahmed.khaled» with a capital
letter, «mohamed. ibrahim» with a space after the dot, or «Fatma Gamal» with a space where the dot goes. Sign-in
names are saved in small letters with no spaces (accounts/user_form.py), so these never matched.

`tidy` turns what was typed into the saved name of one account when that is clear. It is switched on and off
from «الحماية من البرامج الآلية» (SecuritySettings.forgiving_login). Only the name is tidied: the password must
still be exactly right, so this doesn't make an account easier to guess.
"""
import re

from django.contrib.auth import get_user_model

# Some phone keyboards (Turkish layout, set by mistake) write a capital «İ» that turns into «i» plus this dot
# mark when made small; the dot mark is dropped so «İbrahim» becomes «ibrahim».
_DOT_ABOVE = "\u0307"


def _shape(typed):
    """Small letters, no spaces at the ends, no spaces around a dot, and a dot where a space was left inside."""
    name = typed.strip().lower().replace(_DOT_ABOVE, "")
    name = re.sub(r"\s*\.\s*", ".", name)     # «mohamed. ibrahim» / «ibrahim .saleh»
    return re.sub(r"\s+", ".", name)           # «fatma gamal» -> «fatma.gamal»


def tidy(typed):
    """The saved sign-in name of the one account that `typed` means, or `typed` as it was when no account (or
    more than one) matches. Capitals are ignored in the lookup too, for any older account saved with them."""
    typed = typed or ""
    name = _shape(typed)
    if not name:
        return typed
    found = list(get_user_model().objects.filter(username__iexact=name).values_list("username", flat=True)[:2])
    return found[0] if len(found) == 1 else typed
