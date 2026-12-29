"""The URLs' views: each one checks the key and the permission and returns its data (their paths are in routes.py)."""
from django.http import FileResponse  # noqa: E402
from django.urls import reverse  # noqa: E402

from ..api import ApiError, _json, _scope, endpoint  # noqa: E402
from .actions import action_photo_for, data_actions
from .admin_data import (
    data_approval_settings,
    data_deleted_items,
    data_logins,
    data_server,
    data_syslog,
    data_trash,
)
from .analysis_data import data_item_analysis, data_plan_followup, data_readings, data_targets
from .complaint_board import data_complaint_dashboard
from .complaints import complaint_photo_for, data_complaint, data_complaint_lists, data_complaints
from .dashboard_data import data_dashboard
from .departments import data_department_items, data_departments
from .bakery import data_bread_orders
from .claims import claim_photo_for, data_claim, data_claims
from .early import data_early_warnings
from .errors_data import data_errors
from .followup import data_action_followup, data_approvals
from .legal import data_legal_case, data_legal_cases
from .notices import critical_photo_for, data_critical_item, data_notifications
from .org_data import data_jobs, data_people, data_periodic, data_plan, periodic_file_for
from .saved import data_saved_report, data_saved_reports
from .settings_data import data_settings
from .stockouts import data_stockouts
from .stoppages import data_stoppages
from .summaries import data_summaries
from .suppliers import (
    data_supplier_lists,
    data_supplier_report,
    data_supplier_reports,
    supplier_photo_for,
)
from .team_data import data_substitutes, data_team


def _b(request):
    """The branches the key's user may see."""
    return _scope(request)[0]


def _u(request):
    """The key's user: every answer follows their permissions, as over the remote MCP."""
    return request.api_user


def _abs(request, name, pk):
    return request.build_absolute_uri(reverse(name, args=[pk]))


def _file(p, pk):
    try:
        return FileResponse(p.image.open("rb"), content_type="image/jpeg")
    except FileNotFoundError:
        raise ApiError(404, f"photo {pk} file is missing")


@endpoint
def actions(request):
    g = request.GET
    return _json(data_actions(_b(request), g.get("branch"), g.get("from"), g.get("to"), g.get("state"),
                              g.get("limit", 100), g.get("offset", 0), g.get("report"),
                              photo_ref=lambda p: _abs(request, "api_action_photo", p.pk), user=_u(request)))


@endpoint
def action_photo(request, pk):
    return _file(action_photo_for(_b(request), pk, user=_u(request)), pk)


@endpoint
def supplier_reports(request):
    g = request.GET
    return _json(data_supplier_reports(_b(request), g.get("supplier"), g.get("product"), g.get("from"), g.get("to"),
                                       g.get("rejected"), g.get("limit", 100), g.get("offset", 0), user=_u(request)))


@endpoint
def supplier_report(request, pk):
    return _json(data_supplier_report(_b(request), pk, lambda p: _abs(request, "api_supplier_photo", p.pk),
                                      user=_u(request)))


@endpoint
def supplier_photo(request, pk):
    return _file(supplier_photo_for(_b(request), pk, user=_u(request)), pk)


@endpoint
def supplier_lists(request):
    return _json(data_supplier_lists(_b(request), user=_u(request)))


@endpoint
def complaints(request):
    g = request.GET
    return _json(data_complaints(_b(request), g.get("branch"), g.get("from"), g.get("to"), g.get("type"),
                                 g.get("stage"), g.get("department"), g.get("phone"), g.get("q"),
                                 g.get("limit", 100), g.get("offset", 0), user=_u(request)))


@endpoint
def complaint(request, pk):
    return _json(data_complaint(_b(request), pk, lambda p: _abs(request, "api_complaint_photo", p.pk),
                                user=_u(request)))


@endpoint
def complaint_photo(request, pk):
    return _file(complaint_photo_for(_b(request), pk, user=_u(request)), pk)


@endpoint
def complaint_lists(request):
    return _json(data_complaint_lists(_b(request), user=_u(request)))


@endpoint
def plan(request):
    return _json(data_plan(_b(request), request.GET.get("week"), request.GET.get("person"), user=_u(request)))


@endpoint
def periodic(request):
    return _json(data_periodic(_b(request), request.GET.get("kind", "weekly"), request.GET.get("limit", 12),
                               user=_u(request),
                               pdf_ref=lambda kind, pk: _abs(request, f"api_{kind}_file", pk)))


def _pdf(request, kind, pk):
    try:
        return FileResponse(periodic_file_for(_b(request), kind, pk, user=_u(request)).open("rb"),
                            content_type="application/pdf")
    except FileNotFoundError:
        raise ApiError(404, f"{kind} report {pk} file is missing")


@endpoint
def weekly_file(request, pk):
    return _pdf(request, "weekly", pk)


@endpoint
def monthly_file(request, pk):
    return _pdf(request, "monthly", pk)


@endpoint
def people(request):
    return _json(data_people(_b(request), request.GET.get("inactive") in ("1", "true"), user=_u(request)))


@endpoint
def jobs(request):
    return _json(data_jobs(_b(request), user=_u(request)))


@endpoint
def approval_settings(request):
    return _json(data_approval_settings(_b(request), user=_u(request)))


@endpoint
def trash(request):
    g = request.GET
    return _json(data_trash(_b(request), g.get("limit", 100), g.get("offset", 0), user=_u(request)))


@endpoint
def syslog(request):
    g = request.GET
    return _json(data_syslog(_b(request), g.get("area"), g.get("person"), g.get("q"), g.get("from"), g.get("to"),
                             g.get("limit", 100), g.get("offset", 0), user=_u(request)))


@endpoint
def logins(request):
    g = request.GET
    return _json(data_logins(_b(request), g.get("kind"), g.get("user"), g.get("limit", 100), user=_u(request)))


@endpoint
def server(request):
    return _json(data_server(_b(request), request.GET.get("hours", 24), user=_u(request)))


@endpoint
def departments(request):
    g = request.GET
    return _json(data_departments(_b(request), g.get("from"), g.get("to"), user=_u(request)))


@endpoint
def department_items(request):
    g = request.GET
    return _json(data_department_items(_b(request), g.get("state"), g.get("department"), g.get("limit", 100),
                                       g.get("offset", 0), user=_u(request)))


@endpoint
def approvals(request):
    return _json(data_approvals(_b(request), user=_u(request)))


@endpoint
def action_followup(request):
    g = request.GET
    return _json(data_action_followup(_b(request), g.get("from"), g.get("to"), g.get("report"), user=_u(request)))


@endpoint
def item_analysis(request):
    g = request.GET
    return _json(data_item_analysis(_b(request), g.get("from"), g.get("to"), g.get("report"), g.get("type"),
                                    user=_u(request)))


@endpoint
def readings(request):
    g = request.GET
    return _json(data_readings(_b(request), g.get("item"), g.get("from"), g.get("to"), user=_u(request)))


@endpoint
def targets(request):
    return _json(data_targets(_b(request), request.GET.get("report"), user=_u(request)))


@endpoint
def plan_followup(request):
    return _json(data_plan_followup(_b(request), user=_u(request)))


@endpoint
def stockouts(request):
    g = request.GET
    return _json(data_stockouts(_b(request), g.get("from"), g.get("to"), g.get("branch"), g.get("limit"), g.get("offset"),
                                user=_u(request)))


@endpoint
def stoppages(request):
    g = request.GET
    return _json(data_stoppages(_b(request), g.get("from"), g.get("to"), g.get("place"), g.get("limit"), g.get("offset"),
                                user=_u(request)))


@endpoint
def bread_orders(request):
    return _json(data_bread_orders(_b(request), request.GET.get("day"), user=_u(request)))


@endpoint
def early_warnings(request):
    return _json(data_early_warnings(_b(request), user=_u(request)))


@endpoint
def claims(request):
    g = request.GET
    return _json(data_claims(_b(request), g.get("branch"), g.get("state"), g.get("kind"), g.get("limit", 100),
                             g.get("offset", 0), user=_u(request)))


@endpoint
def settings(request):
    return _json(data_settings(_b(request), user=_u(request)))


@endpoint
def saved_reports(request):
    return _json(data_saved_reports(_b(request), user=_u(request)))


@endpoint
def saved_report(request, pk):
    g = request.GET
    return _json(data_saved_report(_b(request), pk, g.get("from"), g.get("to"), g.get("limit", 100),
                                   g.get("offset", 0), user=_u(request)))


@endpoint
def deleted_items(request):
    g = request.GET
    return _json(data_deleted_items(_b(request), g.get("limit", 100), g.get("offset", 0), user=_u(request)))


@endpoint
def dashboard(request):
    g = request.GET
    return _json(data_dashboard(_b(request), g.get("from"), g.get("to"), g.get("report"), g.get("branch"),
                                g.get("type"), user=_u(request)))


@endpoint
def complaint_dashboard(request):
    g = request.GET
    return _json(data_complaint_dashboard(_b(request), g.get("from"), g.get("to"), g.get("branch"), g.get("by"),
                                          user=_u(request)))


@endpoint
def claim(request, pk):
    return _json(data_claim(_b(request), pk, lambda p: _abs(request, "api_claim_photo", p.pk), user=_u(request)))


@endpoint
def claim_photo(request, pk):
    return _file(claim_photo_for(_b(request), pk, user=_u(request)), pk)


@endpoint
def team(request):
    return _json(data_team(_b(request), user=_u(request)))


@endpoint
def substitutes(request):
    return _json(data_substitutes(_b(request), user=_u(request)))


@endpoint
def monthly_summaries(request):
    return _json(data_summaries(_b(request), request.GET.get("month"), user=_u(request)))


@endpoint
def errors(request):
    g = request.GET
    return _json(data_errors(_b(request), g.get("fixed") in ("1", "true"), g.get("limit", 30), g.get("offset", 0),
                             user=_u(request)))


@endpoint
def notifications(request):
    g = request.GET
    return _json(data_notifications(_b(request), g.get("unread") in ("1", "true"), g.get("limit", 50),
                                    g.get("offset", 0), user=_u(request)))


@endpoint
def critical_item(request, pk):
    return _json(data_critical_item(_b(request), pk, lambda p: _abs(request, "api_critical_photo", p.pk),
                                    user=_u(request)))


@endpoint
def critical_photo(request, pk):
    return _file(critical_photo_for(_b(request), pk, user=_u(request)), pk)


@endpoint
def legal_cases(request):
    g = request.GET
    return _json(data_legal_cases(_b(request), g.get("branch"), g.get("stage"), g.get("q"), g.get("limit", 100),
                                  g.get("offset", 0), user=_u(request)))


@endpoint
def legal_case(request, pk):
    return _json(data_legal_case(_b(request), pk, user=_u(request)))
