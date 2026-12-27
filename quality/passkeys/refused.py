"""Saying no: a check raises `Refused` with words for the person, and the page's script shows them."""
from functools import wraps

from django.http import JsonResponse


class Refused(Exception):
    """Not accepted. `text`: why, for the person; `reason`: a few words for the sign-in log; `more`: what else the
    page's script should know (it is sent beside the text)."""

    def __init__(self, text, reason="", **more):
        super().__init__(text)
        self.reason, self.more = reason, more


def says_why(view):
    """For a view that a script calls: `Refused` becomes an answer with its words."""
    @wraps(view)
    def answer(request, *args, **kwargs):
        try:
            return view(request, *args, **kwargs)
        except Refused as why:
            return JsonResponse({"errors": [str(why)], **why.more}, status=422)
    return answer
