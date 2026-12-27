"""A page the phone asked for before the tap: it may never be looked at, so it must leave no trace."""


def is_ahead(request):
    """The service worker is asking for a page the person may open next (nobody is looking at it yet). Such a page isn't
    written on the users page as «بيشوف …», and it doesn't use up the messages waiting for the person."""
    return request.headers.get("X-Page-Ahead") == "1"
