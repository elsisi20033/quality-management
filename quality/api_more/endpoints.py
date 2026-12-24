"""The URLs: each one checks the key and the permission and returns its data; and their OpenAPI description."""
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
from .complaints import complaint_photo_for, data_complaint, data_complaint_lists, data_complaints
from .departments import data_department_items, data_departments
from .claims import data_claims
from .early import data_early_warnings
from .followup import data_action_followup, data_approvals
from .org_data import data_jobs, data_people, data_periodic, data_plan
from .saved import data_saved_report, data_saved_reports
from .settings_data import data_settings
from .suppliers import (
    data_supplier_lists,
    data_supplier_report,
    data_supplier_reports,
    supplier_photo_for,
)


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
                               user=_u(request)))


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


# path, url name, view, summary, query parameters [(name, type, description)]
ROUTES = [
    ("actions", "api_actions", actions, "Corrective actions (and objections to a rating) of the reports, newest "
     "first, with the problem item, the review and photos after the fix",
     [("report", "string", "report key"), ("branch", "integer", "branch id"), ("from", "date", ""), ("to", "date", ""),
      ("state", "string", "open | accepted | rejected | disputed"), ("limit", "integer", "max 500"),
      ("offset", "integer", "")]),
    ("action-photos/<int:pk>", "api_action_photo", action_photo, "Photo after a fix (JPEG)", []),
    ("suppliers/reports", "api_supplier_reports", supplier_reports, "Receiving (supplier) evaluations with "
     "quantities, rejection % and reasons, plus a summary per supplier",
     [("supplier", "integer", "supplier id"), ("product", "integer", "product id"), ("from", "date", ""),
      ("to", "date", ""), ("rejected", "boolean", "only deliveries with something turned back"),
      ("limit", "integer", "max 500"), ("offset", "integer", "")]),
    ("suppliers/reports/<int:pk>", "api_supplier_report", supplier_report, "One receiving evaluation with photo "
     "URLs", []),
    ("suppliers/photos/<int:pk>", "api_supplier_photo", supplier_photo, "Receiving evaluation photo (JPEG)", []),
    ("suppliers/lists", "api_supplier_lists", supplier_lists, "Products, suppliers (contacts) and the rejection "
     "reasons / acceptance notes", []),
    ("complaints", "api_complaints", complaints, "Customer complaints (default: the last 30 days), newest first, "
     "with their review, feedback and the branch's corrective action, plus counts per stage, branch, type, cause, "
     "responsible and department, compensation paid and repeat customers",
     [("branch", "integer", "branch id"), ("from", "date", ""), ("to", "date", ""), ("type", "string", "problem type"),
      ("stage", "string", "safety | capa | feedback | dept | root | done"), ("department", "string", "department name"),
      ("phone", "string", "customer phone (or part of it)"), ("q", "string", "search the details / name / notes"),
      ("limit", "integer", "max 500"), ("offset", "integer", "")]),
    ("complaints/<int:pk>", "api_complaint", complaint, "One complaint in full, with its WhatsApp message, photo "
     "URLs and the same customer's earlier complaints", []),
    ("complaints/photos/<int:pk>", "api_complaint_photo", complaint_photo, "Complaint photo (JPEG)", []),
    ("complaints/lists", "api_complaint_lists", complaint_lists, "The complaint lists: problem types with causes and "
     "responsibles, departments and the jobs they notify, channels, actions, replies, compensation, statuses", []),
    ("plan", "api_plan", plan, "One week's visit plan (Saturday-Friday): per person, planned visits and whether "
     "they were done", [("week", "date", "any day of the week; default this week"), ("person", "integer", "user id")]),
    ("periodic", "api_periodic", periodic, "Weekly reports for management or monthly branch reports that were made "
     "(summary numbers) and their settings",
     [("kind", "string", "weekly | monthly"), ("limit", "integer", "weeks / months, default 12")]),
    ("people", "api_people", people, "Users: job, branches, permissions, Claude access, last seen; delegations",
     [("inactive", "boolean", "include stopped accounts")]),
    ("jobs", "api_jobs", jobs, "Organisation chart: jobs, their permissions and people", []),
    ("approval-settings", "api_approval_settings", approval_settings, "Approval procedure per report: steps, "
     "time limits, automatic approval, who is told, escalation", []),
    ("trash", "api_trash", trash, "Deleted reports", [("limit", "integer", "max 500"), ("offset", "integer", "")]),
    ("syslog", "api_syslog", syslog, "System log: who changed what in users, permissions, items and settings",
     [("area", "string", "part of the system"), ("person", "integer", "user id"), ("q", "string", "search"),
      ("from", "date", ""), ("to", "date", ""), ("limit", "integer", "max 500"), ("offset", "integer", "")]),
    ("logins", "api_logins", logins, "Sign-ins (failed, blocked, new devices) with IP and device; blocked networks "
     "and protection settings", [("kind", "string", "sign-in kind"), ("user", "string", "username contains"),
                                 ("limit", "integer", "max 500")]),
    ("server", "api_server", server, "Server resources now and over the last hours; services and backups",
     [("hours", "integer", "6 | 24 | 72")]),
    ("departments", "api_departments", departments, "Each department between two dates (default: this month): its "
     "reports against their targets, the items it answers for in the branches' reports, complaints and people",
     [("from", "date", ""), ("to", "date", "")]),
    ("department-items", "api_department_items", department_items, "Problem items sent to a department to answer, "
     "newest first", [("state", "string", "open | sent (waiting for the review) | done; default open"),
                      ("department", "integer", "department id (for who sees every department)"),
                      ("limit", "integer", "max 500"), ("offset", "integer", "")]),
    ("approvals", "api_approvals", approvals, "Reports still open in the approval and whose turn it is, this month's "
     "numbers, and the branches whose report due today isn't in yet", []),
    ("actions/followup", "api_action_followup", action_followup, "How the corrective actions were answered (on time, "
     "late, missed, waiting) and how many held: total, per branch and per branch manager",
     [("report", "string", "report key"), ("from", "date", "default: 1st of this month"), ("to", "date", "")]),
    ("analysis", "api_item_analysis", item_analysis, "The items that fail most, per branch and per month, and the "
     "problems found across many branches",
     [("report", "string", "report key"), ("from", "date", ""), ("to", "date", ""),
      ("type", "string", "sales | production | warehouse | bakery")]),
    ("readings", "api_readings", readings, "Readings (e.g. a fridge's temperature) against the allowed range",
     [("item", "integer", "reading item id; default the first"), ("from", "date", "default: 30 days"),
      ("to", "date", "")]),
    ("targets", "api_targets", targets, "Targets per branch and section", [("report", "string", "report key")]),
    ("plan/followup", "api_plan_followup", plan_followup, "How well each person kept to the visit plan, and the "
     "branches that need a visit most", []),
    ("early-warnings", "api_early_warnings", early_warnings, "Branches whose rating dropped (kind score: before / now "
     "in %, span = visits) or whose complaints rose (kind complaints: usual / now, span = days), open and ended lately",
     []),
    ("claims", "api_claims", claims, "Problems the branches reported («البلاغات»), newest first: kind, department, "
     "state, urgency, dates, whether it is late, its log and the reports whose score moved off the branch because of it",
     [("branch", "integer", "branch id"), ("state", "string", "approve | info | new | working | parts | fixed | closed | rejected"),
      ("kind", "string", "maintenance | operations | staff"),
      ("limit", "integer", "max 500"), ("offset", "integer", "")]),
    ("settings", "api_settings", settings, "The settings as they are now: general, report types, cause types and "
     "alerts (the parts the user may open)", []),
    ("saved-reports", "api_saved_reports", saved_reports, "Saved reports of the report builder", []),
    ("saved-reports/<int:pk>", "api_saved_report", saved_report, "One saved report, worked out now",
     [("from", "date", "default: the report's own period"), ("to", "date", ""), ("limit", "integer", "max 500"),
      ("offset", "integer", "")]),
    ("deleted-items", "api_deleted_items", deleted_items, "Everything deleted except reports",
     [("limit", "integer", "max 500"), ("offset", "integer", "")]),
]


def openapi_paths():
    out = {}
    for path, _, _, summary, params in ROUTES:
        p = [{"name": n, "in": "query", "schema": {"type": "string", "format": "date"} if t == "date" else
              {"type": t}, **({"description": d} if d else {})} for n, t, d in params]
        if "<int:pk>" in path:
            p.insert(0, {"name": "id", "in": "path", "required": True, "schema": {"type": "integer"}})
        out["/" + path.replace("<int:pk>", "{id}")] = {"get": {"summary": summary, "parameters": p, "responses": {
            "200": {"description": "OK"}, "401": {"description": "missing / invalid key"}}}}
    return out
