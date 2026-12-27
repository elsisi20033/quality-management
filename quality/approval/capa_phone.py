"""The corrective action saved from a phone (capa-offline.js, offline.js): what is written waits on the phone and is uploaded
from there, item by item: at once, or when the connection is back, maybe from another page and after the stage has ended.

The page's ordinary views answer it. `for_the_phone` turns their answers into ones the phone understands: a page to go to
becomes {"id", "url", "text"}, and a refusal becomes words to show (422), not the 403 / 404 the phone takes for «sign in
again» and «try later», which would keep it waiting forever."""
import functools

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import Http404, JsonResponse
from django.urls import reverse

from .. import workflow
from ..models import Evaluation


def for_the_phone(view):
    """Wraps a view of the corrective action of visit `pk`; requests that don't come from offline.js pass as they are."""
    @functools.wraps(view)
    def answer(request, pk, *args, **kwargs):
        if request.headers.get("X-Entry-Sync") != "1":
            return view(request, pk, *args, **kwargs)
        try:
            response = view(request, pk, *args, **kwargs)
        except (Http404, PermissionDenied):
            return _refused(request, pk)
        if response.status_code == 302:
            return JsonResponse({"id": pk, "url": response.url, "text": _words(request)})
        return response
    return answer


def _words(request):
    """The view's messages, when the page they are for isn't open («offline=1»): the phone shows them itself."""
    if request.POST.get("offline") != "1":
        return ""   # they wait for the page that opens next, as usual
    return " ".join(str(message) for message in messages.get_messages(request))


def _refused(request, pk):
    """Why what came from the phone wasn't saved."""
    e = workflow.scope_for(request.user, Evaluation.objects.filter(pk=pk)).first()
    if e is None:
        return _say("الزيارة دي مابقتش متاحة ليك.")
    if e.status in ("capa", "capa_returned"):
        return _say("البند ده اتقفل، أو الإجراء التصحيحي مابقاش مطلوب منك.")
    if request.POST.get("action") == "submit" and e.capa_submitted_at:
        # sent already: the phone didn't hear the answer the first time, so it sent it again
        return JsonResponse({"id": pk, "url": reverse("detail", args=[pk]), "text": "الإجراء التصحيحي اتبعت."})
    return _say(f"الزيارة حالتها دلوقتي «{e.status_label}»، والإجراء مابقاش بيتعدّل.")


def _say(text):
    return JsonResponse({"errors": [text]}, status=422)
