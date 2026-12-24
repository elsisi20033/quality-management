"""The API's URLs: each one checks the key and returns its data."""
from django.http import FileResponse
from django.urls import reverse

from .core import ApiError, _json, _report_types, endpoint
from .data import (
    data_branches,
    data_evaluation,
    data_evaluations,
    data_items,
    data_report,
    data_shifts,
    photo_for,
)
from .shapes import _photo_url, _user

# ---------------------------------------------------------------- endpoints

@endpoint
def index(request):
    from ..api_more import ROUTES
    types = _report_types(request.api_user)
    base = request.build_absolute_uri("/api/v1/")
    return _json({
        "name": "Quality management API", "version": "1", "read_only": True,
        "key": request.api_token.name, "user": _user(request.api_user),
        "endpoints": {k: base + v for k, v in (
            ("branches", "branches"), ("items", "items"), ("evaluations", "evaluations"),
            ("evaluation", "evaluations/{id}"), ("report", "report"), ("photo", "photos/{id}"),
            ("shifts", "shifts"), ("openapi", "openapi.json"),
            *((name[4:], p.replace("<int:pk>", "{id}")) for p, name, _, _, _ in ROUTES))},
        "reports": [t["key"] for t in types],
        # every report type, also those added from the app: how it's rated, how often, who sees it
        "report_types": types,
    })


# ---------------------------------------------------------------- key API views (the key's user's branches)

def _scope(request):
    """The branches the key's user may see, and the user (whose permissions every answer follows)."""
    from ..permissions import allowed_branches
    return allowed_branches(request.api_user), request.api_user


@endpoint
def branches(request):
    bqs, user = _scope(request)
    return _json(data_branches(bqs, request.GET.get("active") in ("1", "true"), user=user))


@endpoint
def items(request):
    return _json(data_items(request.GET.get("type"), request.GET.get("report"), user=request.api_user))


@endpoint
def evaluations(request):
    g = request.GET
    bqs, user = _scope(request)
    return _json(data_evaluations(bqs, g.get("branch"), g.get("from"), g.get("to"), g.get("order", "new"),
                                  g.get("limit", 100), g.get("offset", 0), g.get("report"), user=user))


@endpoint
def evaluation(request, pk):
    bqs, user = _scope(request)
    return _json(data_evaluation(bqs, pk, lambda ph: _photo_url(request, ph), user=user,
                                 action_photo_ref=lambda ph: request.build_absolute_uri(
                                     reverse("api_action_photo", args=[ph.pk]))))


@endpoint
def report_view(request):
    g = request.GET
    bqs, user = _scope(request)
    return _json(data_report(bqs, g.get("branch"), g.get("from"), g.get("to"), g.get("report"), user=user))


@endpoint
def shifts(request):
    bqs, user = _scope(request)
    return _json(data_shifts(bqs, request.GET.get("date"), user=user))


@endpoint
def photo(request, pk):
    bqs, user = _scope(request)
    p = photo_for(bqs, pk, user=user)
    try:
        return FileResponse(p.image.open("rb"), content_type="image/jpeg")
    except FileNotFoundError:
        raise ApiError(404, f"photo {pk} file is missing")
