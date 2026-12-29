"""The page «فيديوهات الشرح», and what the player tells the server: where the person stopped, and the card they closed."""
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from ..models import GuideVideo, GuideView
from .common import may_watch, mine, settings, with_views


def guides_page(request):
    videos = with_views(request.user, mine(request.user))
    return render(request, "quality/guides/page.html", {
        "job_videos": [v for v in videos if v.for_job], "topics": [v for v in videos if not v.for_job]})


def _view(request, pk):
    """This person's row for the video, locked: two answers of the player can arrive together."""
    video = get_object_or_404(GuideVideo, pk=pk)
    if not may_watch(request.user, video):
        raise PermissionDenied
    GuideView.objects.get_or_create(video=video, user=request.user)
    return video, GuideView.objects.select_for_update().get(video=video, user=request.user)


@require_POST
@transaction.atomic
def guide_seen(request, pk):
    """The player says where the person is now (`at`, in seconds). Far enough = watched."""
    video, view = _view(request, pk)
    at = request.POST.get("at", "")
    if not (at.isascii() and at.isdigit() and len(at) < 7):
        return JsonResponse({"error": "at"}, status=400)
    view.at = min(int(at), video.seconds)
    if not view.done_at and view.at * 100 >= video.seconds * settings().done_percent:
        view.done_at = timezone.now()
    view.save(update_fields=["at", "done_at"])
    return JsonResponse({"done": bool(view.done_at)})


@require_POST
@transaction.atomic
def guide_hide(request, pk):
    """The ✕ of the card: it doesn't come back for this video."""
    _, view = _view(request, pk)
    view.hidden_at = timezone.now()
    view.save(update_fields=["hidden_at"])
    return JsonResponse({"hidden": True})
