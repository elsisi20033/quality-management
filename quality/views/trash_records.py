"""The buttons of «المحذوفات» for everything that isn't a report (a complaint, a user, a branch …): bring it back
or delete it for good. What is kept, and how, is in quality/deleted/."""
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect

from .. import deleted
from ..permissions import require


def _record(request, pk):
    return get_object_or_404(deleted.visible(request.user), pk=pk)


@require("trash.edit")
def deleted_restore(request, pk):
    record = _record(request, pk)
    if request.method != "POST":
        return redirect("trash")
    error = deleted.restore(record, request.user)
    if error:
        messages.error(request, f"«{record.object_label}»: {error}")
    else:
        messages.success(request, f"رجع {record.model} «{record.object_label}».")
    return redirect("trash")


@require("trash.delete")
def deleted_purge(request, pk):
    record = _record(request, pk)
    if request.method != "POST":
        return redirect("trash")
    deleted.purge(record, request.user)
    messages.success(request, f"اتمسح {record.model} «{record.object_label}» نهائياً.")
    return redirect("trash")
