"""«صانع التقارير»: the report as an Excel file or a PDF (the same table as the page, every row read, with the
totals). Both are made in the background like the reports list's files (quality/exports/: «builder» source): the
person keeps working and gets a notification when the file is ready."""
import io
from urllib.parse import urlencode

from django.http import QueryDict
from django.template.loader import render_to_string
from django.utils import timezone
from openpyxl import Workbook

from .. import pdf as pdf_file
from ..excel import _sheet
from ..general import current as general
from ..permissions import can
from .run import run
from .saved import find
from .sources import available
from .spec import Spec

# the parts of the page's address a report needs (everything else sent with the request is left out)
KEYS = ("data", "run", "from", "to", "c", "b", "fk", "fo", "fv", "g1", "p1", "g2", "p2", "m", "sort", "desc",
        "saved")


def clean(params):
    """What is kept with a background request: the report's address."""
    pairs = [(k, v) for k in KEYS for v in (params.getlist(k) if hasattr(params, "getlist") else
                                            [params[k]] if k in params else [])]
    return {"query": urlencode(pairs)}


def chosen(user, params):
    """(the kind of data, the report's choices, its title) for `params` (a QueryDict), or None when not allowed."""
    if not can(user, "builder.view"):
        return None
    src = next((s for s in available(user) if s.key == params.get("data")), None)
    if src is None:
        return None
    spec = Spec.read(src, src.fields(user), params)
    current = find(user, params.get("saved", ""))
    return src, spec, (current.name if current else src.label)


def _params(params):
    return QueryDict(params["query"]) if "query" in params else params


def may(user, params):
    """Whether this person may take the report as a file: the export permission, besides opening the builder."""
    return can(user, "export.view") and chosen(user, _params(params)) is not None


def describe(user, params):
    _, spec, title = chosen(user, _params(params))
    return f"{title} — من {spec.start} إلى {spec.end}"


def _value(cell):
    v = cell.value
    return round(v, 1) if isinstance(v, float) else v


def xlsx(title, result, period):
    """The .xlsx bytes. `period`: the page footer («من … إلى …»)."""
    wb = Workbook()
    rows = [[_value(c) for c in row] for row in result.rows]
    if result.total:
        rows.append([_value(c) for c in result.total])
    if result.summary:   # totals chosen without a grouping: under the list, one per line
        rows.append([])
        rows += [[name, cell.text] for name, cell in result.summary]
    widths = [max(10, min(45, len(h) + 4)) for h in result.headers]
    ws = _sheet(wb, (title or "تقرير")[:31].replace("/", "-"), result.headers, rows, widths,
                pct_cols=result.pct_columns, first=True)
    ws.oddFooter.center.text = period
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def pdf(user, title, result, period, base_url):
    html = render_to_string("quality/builder/pdf.html", {
        "report_title": title, "scope": period, "result": result,
        "generated_by": user.first_name or user.username, "generated_at": timezone.localtime()})
    return pdf_file.make(html, base_url)


def make(user, fmt, params, base_url):
    """(the file's bytes, its name) for the background worker, or for the page when it is made while waiting."""
    _, spec, title = chosen(user, _params(params))
    s = general()
    result = run(user, spec, limit=min(s.builder_pdf_rows, s.builder_rows) if fmt == "pdf" else None)
    period = f"من {spec.start} إلى {spec.end}"
    name = f"{title}-{spec.start}-{spec.end}".replace(" ", "-")
    if fmt == "pdf":
        return pdf(user, title, result, period, base_url), name + ".pdf"
    return xlsx(title, result, period), name + ".xlsx"


# the background reports (quality/exports/) make the builder's files too
from ..exports import Source as _ExportSource, register as _register  # noqa: E402

_register(_ExportSource("builder", may, describe, make, clean=clean))
