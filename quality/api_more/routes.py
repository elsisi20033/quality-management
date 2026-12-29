"""The paths of these URLs, and what the documentation (OpenAPI) says about each one."""
from .endpoints import (
    action_followup, action_photo, actions, approval_settings, approvals, claim, claim_photo, claims, complaint,
    complaint_dashboard, complaint_lists, complaint_photo, complaints, bread_orders, critical_item, critical_photo, dashboard,
    deleted_items, department_items, departments, early_warnings, errors, item_analysis, jobs, legal_case, legal_cases, logins,
    monthly_file, monthly_summaries, notifications, people, periodic, plan, plan_followup, readings,
    saved_report, saved_reports, server, settings, stockouts, stoppages, substitutes, supplier_lists, supplier_photo, supplier_report,
    supplier_reports, syslog, targets, team, trash, weekly_file,
)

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
    ("stockouts", "api_stockouts", stockouts, "Products that ran out in the branches: what is out now, and a period's "
     "log (default: the last 30 days) with how long each product and branch was out",
     [("branch", "integer", "branch id"), ("from", "date", ""), ("to", "date", ""), ("limit", "integer", "max 500"),
      ("offset", "integer", "")]),
    ("stoppages", "api_stoppages", stoppages, "When the branches and the call centre stopped working: what is stopped now, "
     "and a period's log (default: the last 30 days) with the reasons and how long each place was stopped",
     [("place", "string", "branch id, or centre = the call centre"), ("from", "date", ""), ("to", "date", ""),
      ("limit", "integer", "max 500"), ("offset", "integer", "")]),
    ("bread-orders", "api_bread_orders", bread_orders, "Bread orders from the bakery: the coming ones, or those of a day: "
     "delivery time, deadline, whether it is closed, and each branch's quantities",
     [("day", "date", "default: the orders not delivered yet")]),
    ("claims", "api_claims", claims, "Problems the branches reported («البلاغات»), newest first: kind, department, "
     "state, urgency, dates, whether it is late, its log and the reports whose score moved off the branch because of it",
     [("branch", "integer", "branch id"), ("state", "string", "approve | info | new | working | parts | fixed | closed | rejected | "
                                   "late | charge (waiting for the quality team's decision)"),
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
    ("dashboard", "api_dashboard", dashboard, "The dashboard of one report: averages against the period before and the "
     "targets, branches from the weakest, trend, weakest items and sections, repeated problems, branches not visited",
     [("report", "string", "report key"), ("branch", "integer", "branch id"),
      ("type", "string", "sales | production | warehouse | bakery"), ("from", "date", "default: the page's period"),
      ("to", "date", "")]),
    ("complaints/dashboard", "api_complaint_dashboard", complaint_dashboard, "The complaints dashboard: against the "
     "period before, per branch, week by week, by hour / weekday / date, by type, cause, department, driver and "
     "channel, and who paid the compensation",
     [("branch", "integer", "branch id"), ("from", "date", "default: the page's period"), ("to", "date", ""),
      ("by", "string", "order | complaint: the time the hours are counted by")]),
    ("claims/<int:pk>", "api_claim", claim, "One claim in full, with its photo URLs before and after the repair and who "
     "it waits for", []),
    ("claims/photos/<int:pk>", "api_claim_photo", claim_photo, "Claim photo (JPEG)", []),
    ("team", "api_team", team, "The people under the key's user in the organisation chart: online, what they are "
     "doing, branches, this week's reports, and who stopped opening the app", []),
    ("substitutes", "api_substitutes", substitutes, "Who takes whose approvals while they are away", []),
    ("monthly-summaries", "api_monthly_summaries", monthly_summaries, "The paragraphs written for a month's branch "
     "reports and whether they were approved", [("month", "date", "any day of the month; default the last one")]),
    ("weekly/<int:pk>.pdf", "api_weekly_file", weekly_file, "A weekly report (PDF; ids in /periodic)", []),
    ("monthly/<int:pk>.pdf", "api_monthly_file", monthly_file, "A branch's monthly report (PDF; ids in /periodic)", []),
    ("errors", "api_errors", errors, "The app's own faults: what, where, how many times",
     [("fixed", "boolean", "the ones marked as fixed"), ("limit", "integer", "max 500"), ("offset", "integer", "")]),
    ("notifications", "api_notifications", notifications, "The notifications of the key's user (reading them here "
     "doesn't mark them as read)",
     [("unread", "boolean", "only the unread ones"), ("limit", "integer", "max 500"), ("offset", "integer", "")]),
    ("critical-items/<int:pk>", "api_critical_item", critical_item, "The critical item rated 0 an alert is about "
     "(its page is /critical/<id>/)", []),
    ("critical-items/photos/<int:pk>", "api_critical_photo", critical_photo, "Critical item photo (JPEG)", []),
    ("legal/cases", "api_legal_cases", legal_cases, "Legal reports against the branches («المحاضر»), newest first: case "
     "numbers, hearing, the rulings of both degrees with their penalties; plus the penalties and endings to choose from",
     [("branch", "integer", "branch id"), ("stage", "string", "waiting | first | second: the latest ruling there is"),
      ("q", "string", "search the case numbers / kind / authority"), ("limit", "integer", "max 500"),
      ("offset", "integer", "")]),
    ("legal/cases/<int:pk>", "api_legal_case", legal_case, "One legal report in full", []),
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
