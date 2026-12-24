"""«الإعدادات › الأخطاء»: what broke, how many times and where, and the button «اتصلّح»."""
from django.contrib import messages
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from ..general import current
from ..models import AppError
from ..permissions import require

PER_PAGE = 30


@require("server.view")
def errors_page(request):
    """The open faults, or with ?show=fixed the ones marked as fixed."""
    fixed = request.GET.get("show") == "fixed"
    rows = AppError.objects.filter(fixed_at__isnull=not fixed)
    return render(request, "quality/errors/page.html", {
        "page": Paginator(rows, PER_PAGE).get_page(request.GET.get("page")), "fixed": fixed,
        "open_count": AppError.objects.filter(fixed_at=None).count(), "keep_days": current().errors_keep_days})


@require_POST
@require("server.view")
def error_fixed(request, pk):
    """«اتصلّح»: out of the open list; if it happens again it comes back and is told about again."""
    error = get_object_or_404(AppError, pk=pk)
    AppError.objects.filter(pk=error.pk).update(fixed_at=timezone.now())
    messages.success(request, "اتعلّم إنه اتصلّح. لو حصل تاني هيرجع هنا ويوصلك تنبيه.")
    return redirect("errors")
