"""The videos one person sees, and how far they got in each. Read once per page (page_memo): the menu, the card and the
button all ask."""
from ..models import GuideSettings, GuideVideo, GuideView
from ..page_memo import once
from ..permissions import can, role_choices, role_of


def settings():
    return once("guide settings", GuideSettings.get)


def job_choices():
    """Every job, and the system admin."""
    jobs = role_choices()
    return jobs if "admin" in dict(jobs) else [("admin", "مدير النظام"), *jobs]


def mine(user):
    """The working videos meant for this person's job, in order."""
    role = role_of(user)
    videos = once("guide videos", lambda: list(GuideVideo.objects.filter(active=True)))
    return [v for v in videos if role in v.jobs]


def may_watch(user, video):
    return can(user, "guide_settings.edit") or (video.active and role_of(user) in video.jobs)


def with_views(user, videos):
    """`videos`, each with `view`: what this person did with it (an empty one when they never opened it)."""
    seen = {v.video_id: v for v in GuideView.objects.filter(user=user, video__in=videos)} if videos else {}
    for video in videos:
        video.view = seen.get(video.pk) or GuideView(video=video, user=user)
        video.percent = min(video.view.at * 100 // video.seconds, 100) if video.seconds else 0
    return videos


def card_for(user):
    """Their job's video for the card on their first page: not finished, and its card not closed."""
    if not settings().home_card:
        return None
    waiting = with_views(user, [v for v in mine(user) if v.for_job])
    return next((v for v in waiting if not v.view.done_at and not v.view.hidden_at), None)


def button_for(user, place):
    """The video «شرح الصفحة دي» opens on this page, or None."""
    if not user.is_authenticated or not settings().page_button:
        return None
    return next(iter(with_views(user, [v for v in mine(user) if place in v.places][:1])), None)
