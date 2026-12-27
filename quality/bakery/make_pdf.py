"""The bakery's PDF for one closed order: how much of each bread every branch gets, and the totals to make. The alert at
the deadline opens it. A closed order never changes, so the file is made when it is opened and always says the same."""
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.template.loader import render_to_string
from django.utils import timezone

from .. import pdf as pdf_file
from ..brand import brand_logo
from ..models import BakeryBatch
from ..permissions import require
from .common import seen_branches
from .sheet import sheet
from .slots import Slot
from .times import time_words


def make_pdf(batch, user, base_url):
    """(the PDF's bytes, its file name)."""
    slot = Slot(batch.round, batch.day, batch.deliver_at, batch.deadline_at, batch)
    found = sheet([slot], seen_branches(user))[0]
    if not found["any"]:
        raise Http404   # nothing was asked for
    html = render_to_string("quality/bakery/make_pdf.html", {
        "report_title": f"المطلوب من الفرن: أوردر {time_words(slot.deliver_at)}", "scope": f"{slot.day:%d/%m/%Y}",
        "slot": slot, "rows": [row for row in found["rows"] if row["any"]], "totals": found["totals"], **brand_logo()})
    when = timezone.localtime(slot.deliver_at)
    return pdf_file.make(html, base_url), f"bakery-{slot.day:%Y%m%d}-{when:%H%M}.pdf"


@require("bread_make.view")
def bakery_pdf(request, pk):
    from ..views.export import pdf_response   # here: the views import the parts of the app
    batch = get_object_or_404(BakeryBatch.objects.select_related("round").exclude(closed_at=None), pk=pk)
    return pdf_response(*make_pdf(batch, request.user, request.build_absolute_uri("/")))
