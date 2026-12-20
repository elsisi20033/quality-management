"""The customer's phone number on a complaint: who sees it, and stars for everyone else.

Only whoever has «complaint_phone.view» (ticked on the job's or the user's permissions: the call centre, the branch
manager, the delivery manager and his area manager at first) sees the real number. Everyone else sees stars, on
every page, in the Excel file, the WhatsApp message and the API. It is hidden on the server, so the number never
reaches their screen.

Someone who can't see numbers can still search by a customer's number, but only by the whole number (a part of it
would let them guess it digit by digit). The «customers who complained more than once» lists link to a complaint
(`same=<id>`) instead of putting the number in the address."""
from django.db.models import Count, Max, Q

from ..permissions import can
from .common import PHONE_RE, clean_phone

CAP = "complaint_phone.view"

# what is shown instead of the number (the same length for every number, so the length gives nothing away)
HIDDEN = "***********"


def sees_phone(user):
    """May `user` see customers' numbers? (None = the server itself, e.g. the import command.)"""
    return user is None or can(user, CAP)


def shown(phone, show):
    """The number as this person may see it: the number itself, or stars."""
    if show or not phone:
        return phone
    return HIDDEN


def search_q(text, show):
    """The filter for a number typed in a search box, or None when nothing should be searched by number.
    Whoever sees numbers may type part of one; the others only a whole number."""
    phone = clean_phone(text)
    if not phone:
        return None
    if show:
        return Q(phone__contains=phone)
    return Q(phone=phone) if PHONE_RE.match(phone) else None


def repeat_customers(qs, limit, show):
    """The customers who complained more than once in `qs` (the most first):
    [{phone (as this person may see it), n, name, ref (the id of their last complaint, to list them all)}]."""
    rows = list(qs.values("phone").annotate(n=Count("id"), ref=Max("id")).filter(n__gt=1).order_by("-n")[:limit])
    names = dict(qs.filter(phone__in=[r["phone"] for r in rows]).exclude(customer="")
                 .values_list("phone", "customer"))
    return [{"phone": shown(r["phone"], show), "n": r["n"], "name": names.get(r["phone"], ""), "ref": r["ref"]}
            for r in rows]


def same_customer(qs, ref):
    """`qs` narrowed to the customer of complaint `ref` (one of `qs`, so one this person may open)."""
    if not str(ref).isdigit():
        return qs.none()
    phone = qs.filter(pk=int(ref)).values_list("phone", flat=True).first()
    return qs.filter(phone=phone) if phone else qs.none()
