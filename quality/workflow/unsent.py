"""«كتبت ومابعتش»: the branch manager wrote in the corrective action, then stopped without pressing «إرسال». They are
told once, `capa_unsent_hours` after the last thing they wrote; again only if they write more and stop again."""
from .capa_items import _set
from .deadlines import hours_between
from .people import capa_writers
from .ready_items import split
from .telling import alert, capa_url, name, notify


def unsent_items(e):
    """The items written in this step and not sent since."""
    return [a for a in e.actions.select_related("line").prefetch_related("photos")
            if a.mode and not a.settled and a.updated_at and a.updated_at > e.stage_at
            and (a.sent_at is None or a.updated_at > a.sent_at)]


def tell_unsent(e, pol, now):
    """Reminds whoever writes the action of what is waiting for «إرسال». Returns whether it did."""
    if not pol.capa_unsent_hours or not e.stage_at:
        return False
    written = unsent_items(e)
    if not written:
        return False
    last = max(a.updated_at for a in written)
    if e.capa_unsent_at and e.capa_unsent_at >= last:   # told since
        return False
    if hours_between(last, now, pol) < pol.capa_unsent_hours:
        return False
    _set(e, capa_unsent_at=now)
    pks = {a.pk for a in written}
    ready = sum(1 for a in split(e, pol)[0] if a.pk in pks)
    state = f"{ready} جاهز للإرسال" if ready else "لسه ناقصهم حاجة"
    notify(capa_writers(e.branch, pol, e),
           alert("capa_unsent", العدد=len(written), الحالة=state, الزيارة=name(e)), capa_url(e))
    return True
