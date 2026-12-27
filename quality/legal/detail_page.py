"""One محضر with both rulings, and deleting it."""
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render

from .. import undo
from ..permissions import require
from .common import locked, scoped


@require("legal.view", "legal.edit")
def legal_detail(request, pk):
    return render(request, "quality/legal/detail.html", {"c": get_object_or_404(scoped(request.user), pk=pk)})


@require("legal.delete")
def legal_delete(request, pk):
    if request.method != "POST":
        return redirect("legal_detail", pk=pk)
    with transaction.atomic():
        case = locked(request.user, pk)
        name = str(case)
        case.delete()
    undo.deleted(request, f"اتمسح محضر «{name}».")
    return redirect("legal")
