"""The notifications page: open one, mark as read / done, or all of them at once, and pick the kinds that reach the
phone."""
from django.contrib import messages
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from .. import push_kinds
from ..live import MOST_NOTIFICATIONS


def notifications(request):
    """The bell's page. Opening it no longer marks everything read: each one is read when opened or marked,
    and can be deleted (swiped away on the phone)."""
    items = list(request.user.notifications.all()[:MOST_NOTIFICATIONS])
    return render(request, "quality/notifications.html", {
        "items": items, "unread_here": sum(1 for n in items if not n.read),
        "phone_kinds": push_kinds.choices(request.user)})


def notification_kinds(request):
    """«إشعارات الموبايل»: the kinds of notification this person wants on the phone (POST: the ticked ones)."""
    if request.method == "POST":
        off = push_kinds.save_choices(request.user, request.POST.getlist("kind"))
        messages.success(request, "اتحفظ: كل الإشعارات هتوصل الموبايل." if not off else
                         f"اتحفظ: {len(off)} نوع مش هيوصل الموبايل (بيفضل يظهر في الجرس).")
    return redirect(reverse("notifications") + "#phoneKinds")


def _notif_done(request, text=None):
    if request.headers.get("x-requested-with") == "fetch":
        return JsonResponse({"ok": True, "unread": request.user.notifications.filter(read=False).count()})
    if text:
        messages.success(request, text)
    return redirect("notifications")


def notification_open(request, pk):
    """Follow a notification's link and mark it read."""
    n = get_object_or_404(request.user.notifications, pk=pk)
    if not n.read:
        n.read = True
        n.save(update_fields=["read"])
    return redirect(n.url if n.url.startswith("/") and not n.url.startswith("//") else "notifications")


def notification_action(request, pk, action):
    n = get_object_or_404(request.user.notifications, pk=pk)
    if action not in ("read", "unread", "delete"):
        raise Http404
    if request.method != "POST":
        return redirect("notifications")
    if action == "delete":
        n.delete()
        return _notif_done(request, "اتمسح التنبيه.")
    n.read = action == "read"
    n.save(update_fields=["read"])
    return _notif_done(request)


def notifications_bulk(request, action):
    """«علّم الكل مقروء» (read) and «امسح الكل» (clear: every notification, read or not)."""
    if action not in ("read", "clear"):
        raise Http404
    if request.method != "POST":
        return redirect("notifications")
    mine = request.user.notifications
    if action == "read":
        mine.filter(read=False).update(read=True)
        return _notif_done(request, "كل التنبيهات بقت مقروءة.")
    count, _ = mine.all().delete()
    return _notif_done(request, f"اتمسحت كل التنبيهات ({count})." if count else "مفيش تنبيهات تتمسح.")
