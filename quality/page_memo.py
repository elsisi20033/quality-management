"""Reading the same settings once while one page is made. A page with a hundred reports asks «what are the approval
settings?», «which branches does this person see?» for every one of them: between the start and the end of the
page the first answer is kept and given again, instead of a hundred equal database queries.

Only while that page is being shown (GET). Anything that saves, and all background work, always reads the database."""
from contextvars import ContextVar

_kept = ContextVar("page_memo", default=None)


def once(key, read):
    """The answer of `read()`, kept under `key` till the page is done (read every time outside such a page)."""
    kept = _kept.get()
    if kept is None:
        return read()
    if key not in kept:
        kept[key] = read()
    return kept[key]


class ReadsOnce:
    """The last middleware (settings.MIDDLEWARE): keeps the answers of `once` while a page is being made."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method != "GET":
            return self.get_response(request)
        token = _kept.set({})
        try:
            return self.get_response(request)
        finally:
            _kept.reset(token)
