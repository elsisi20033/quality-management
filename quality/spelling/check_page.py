"""The address spelling-fix.js calls when a person stops typing: the text goes in, the changes come out."""
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from ..models import Branch, MenuProduct
from . import changes, hiding, services
from .places import active, settings_now

LONGEST = 3000   # letters: a longer text is saved as it is


def kept_words(s):
    """Words that are never changed: the settings' list, the branches and the products of the menu."""
    names = [*s.keep_words.split("\n"), *Branch.objects.values_list("name", flat=True),
             *MenuProduct.objects.values_list("name", flat=True)]
    return {word.strip(changes.EDGES) for name in names for word in name.split()} - {""}


@require_POST
def spelling_check(request):
    """{"ok", "parts", "changes", "ask"} (changes.compare), or {"ok": False}: the person saves as usual."""
    text = request.POST.get("text", "")
    if not active(request.POST.get("place", ""), request.user) or not text.strip() or len(text) > LONGEST:
        return JsonResponse({"ok": False})
    s = settings_now()
    hidden, back = hiding.hide(text, request.POST.getlist("name"))
    answer = services.ask(s, hidden)
    if answer is None:
        return JsonResponse({"ok": False})
    parts, found, ask = changes.compare(hidden, *answer, keep=kept_words(s), minor=s.minor)
    return JsonResponse({"ok": True, "parts": [hiding.show(p, back) for p in parts], "changes": found, "ask": ask})
