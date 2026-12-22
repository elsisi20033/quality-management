"""Sending the corrective action item by item («كل بند خلص يتبعت لوحده», a switch in «إعدادات الاعتماد»).

- «إرسال» sends the items that need nothing more, and leaves the others with the branch manager.
- The review starts once every item was sent, or when the report's last deadline comes: then the finished items go
  to the review, and the others close with no action (`unanswered`), so one missing item doesn't lose the rest.
- An item whose fix date hasn't come yet may be sent without its after-fix photo; the photo is asked for on that day
  (`photo_owed`), and is added from the corrective action page even after the visit closed."""
from django.utils import timezone

from .people import capa_writers
from .telling import _log, alert, capa_url, name, notify, tell


def mark_sent(a, pol, now=None):
    """Item `a` was sent: keep when, and whether its after-fix photo is still to come."""
    a.sent_at = a.sent_at or now or timezone.now()
    a.photo_owed = pol.capa_photo and a.mode == "action" and not a.fix_photos
    a.save(update_fields=["sent_at", "photo_owed"])


def split(e, pol):
    """The items still asked for, in two lists: (need nothing more, still miss something)."""
    from ..approval.capa_item import missing_of
    ready, left = [], []
    for a in e.actions.select_related("line", "cause_type__department", "picked_dept").prefetch_related("photos"):
        if not a.settled:
            (left if missing_of(e, a, pol.asks_photo(a), pol) else ready).append(a)
    return ready, left


def send_ready(e, user, ready, pol):
    """Sends the finished items while others are still missing something. Returns how many are sent for the first
    time."""
    new = [a for a in ready if not a.sent_at]
    for a in ready:   # all of them: an item sent before may have been edited since
        mark_sent(a, pol)
    if new:
        _log(e, user, "capa_items_sent", f"{len(new)}")
    return len(new)


def finish_with_ready(e, pol):
    """The last deadline came with some items finished: they go to the review and the others close unanswered.
    False when there is nothing to send (then the report closes without a corrective action, see sweep.py)."""
    if not pol.send_ready:
        return False
    ready, left = split(e, pol)
    fresh = [a for a in ready if a.review != "accepted"]   # after a rejection: not those accepted before
    if not fresh:
        return False
    for a in left:
        a.unanswered = True
        a.save(update_fields=["unanswered"])
    writer = next((a.updated_by for a in fresh if a.updated_by), None)
    submit_capa(e, writer, pol, on_time_out=True)
    if left:
        tell(e, "capa_partial", alert("capa_partial", الزيارة=name(e), المكتوب=len(fresh), الناقص=len(left)),
             capa_url(e), pol, also=capa_writers(e.branch, pol, e))
    return True


def ask_owed_photos(now=None):
    """Once per item, on its fix date: whoever wrote the action is asked for the after-fix photo. Returns how many."""
    from ..models import CorrectiveAction
    from .deadlines import policy
    today = timezone.localdate(now) if now else timezone.localdate()
    asked = 0
    for a in (CorrectiveAction.objects.filter(photo_owed=True, photo_asked=False, due__lte=today, superseded="",
                                              evaluation__deleted_at__isnull=True)
              .select_related("line", "evaluation__branch")):
        a.photo_asked = True
        a.save(update_fields=["photo_asked"])
        e = a.evaluation
        notify(capa_writers(e.branch, policy(e.kind), e),
               alert("capa_photo_due", البند=a.line.item_name[:60], الزيارة=name(e)), f"{capa_url(e)}#item-{a.pk}")
        asked += 1
    return asked


# imported last: steps.py uses mark_sent above
from .steps import submit_capa  # noqa: E402
