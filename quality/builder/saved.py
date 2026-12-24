"""«صانع التقارير»: the reports people saved, and who sees each one (its owner, the jobs it is shared with, or
everyone who has the builder)."""
from django.http import QueryDict

from ..models import SavedReport
from ..permissions import role_of
from .sources import available
from .spec import Spec


def visible(user):
    """The saved reports this person may open, of the kinds of data they may still use."""
    sources = {s.key for s in available(user)}
    role = role_of(user)
    out = []
    for r in SavedReport.objects.select_related("owner"):
        if r.source in sources and (r.owner_id == user.pk or r.everyone or role in (r.roles or [])):
            if r.owner_id != user.pk:   # what the owner filtered by may be something this person can't see
                r.query = clean_query(user, r.query)[1]
            out.append(r)
    return out


def find(user, pk):
    """The saved report `pk` if this person may open it, else None."""
    return next((r for r in visible(user) if str(r.pk) == str(pk)), None)


def clean_query(user, query):
    """(source key, the address written back from what is allowed) of the address a report was saved with, or
    (None, "") when its kind of data isn't allowed to this person."""
    data = QueryDict(query or "")
    src = next((s for s in available(user) if s.key == data.get("data")), None)
    if src is None:
        return None, ""
    return src.key, Spec.read(src, src.fields(user), data).query()
