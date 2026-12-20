"""The kinds of background report («sources»): what makes each one's file, who may ask for it and its short name.

A part of the app that wants its PDF / Excel made in the background adds a Source here (or calls `register` from its
own file) and asks for it with `exports.start(user, "<source>", "pdf" | "xlsx", params, base_url)`."""


class Source:
    """One kind of background report.

    - may(user, params) → bool: whether this person may ask for it with these params.
    - describe(user, params) → str: its short name in the list («تقرير الجودة — فرع س — …»).
    - make(user, fmt, params, base_url) → (bytes, file name): the file itself.
    - clean(params) → dict: only what it needs from what was sent (kept with the request as JSON).
    - formats: the formats it can make."""

    def __init__(self, key, may, describe, make, clean=dict, formats=("pdf", "xlsx")):
        self.key, self.may, self.describe, self.make = key, may, describe, make
        self.clean, self.formats = clean, tuple(formats)


SOURCES = {}


def register(source):
    SOURCES[source.key] = source
    return source


def source(key):
    """The Source called `key` (KeyError when there's none)."""
    return SOURCES[key]


# ---------- the PDF and Excel of the reports list (views/export.py) ----------

def _list_params(params):
    from ..views.export import PARAMS
    return {k: str(params.get(k) or "") for k in PARAMS}


def _list_may(user, params):
    from ..views.export import may_export
    return may_export(user, params)


def _list_describe(user, params):
    from ..views.export import describe
    return describe(user, params)


def _list_make(user, fmt, params, base_url):
    from ..views.export import make_pdf, make_xlsx
    return make_pdf(user, params, base_url) if fmt == "pdf" else make_xlsx(user, params)


register(Source("list", _list_may, _list_describe, _list_make, clean=_list_params))
