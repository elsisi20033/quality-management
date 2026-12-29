"""MCP server for the quality-management app (read-only).

It talks to the app's REST API, so it can run on any computer that can reach the app.

Setup:
    pip install "mcp==2.3.0"
    QUALITY_API_URL=https://<host>:8443/api/v1  QUALITY_API_KEY=qa_...  python quality_mcp.py

Create the key on the app's "API و MCP" page. It sees with its user's permissions, like the remote MCP.
"""
import json
import os
import urllib.error
import urllib.parse
import urllib.request

from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations

API_URL = os.environ.get("QUALITY_API_URL", "").rstrip("/")
API_KEY = os.environ.get("QUALITY_API_KEY", "")
TIMEOUT = 30
READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=False)

server = MCPServer(
    name="quality-app",
    title="إدارة الجودة",
    version="1.0.0",
    instructions=(
        "Read-only access to the quality-management system: branches, checklist items, reports with scores, "
        "problems and notes, period reports, and shifts. Three kinds of report (the `report` argument): "
        "'quality' (quality evaluations, one per branch per day plus one night visit), 'maintenance' (weekly "
        "maintenance report) and 'visit' (branch visits by branch / operations managers, unrelated to quality); "
        "reports added in the app have "
        "keys like 'r4' (a checklist report: 1 = done, 0 = not done). Quality and maintenance "
        "ratings: 2 = compliant (full score), 1 = partial (half), 0 = non-compliant. Visit ratings: 3 = "
        "excellent, 2 = acceptable, 1 = weak. Items can also have their own scale (rating out of `out_of`, "
        "with `rating_label`; `problem` = needs a corrective action). Grades (`grade`: good / mid / bad) follow the app's general settings (at first good >= 90%, mid >= 75%). Problem status: "
        "recurring (2+ visits and still there), open (first time), improved (no longer a problem in the latest visit). "
        "Each report says where the phone was when it was saved (place). Also: corrective actions and objections, "
        "supplier / receiving evaluations, customer complaints, the visit plan, weekly and monthly reports, people and jobs, approval "
        "settings, deleted reports, the system log, sign-ins and the server; departments and their items, what waits "
        "for approval, following up the corrective actions and the visit plan, item analysis, readings, targets, "
        "saved reports and the app's settings; the dashboards of the reports and the complaints, your team, substitutes, "
        "your notifications and the app's errors. Dates are YYYY-MM-DD. Names and notes "
        "are in Arabic; answer in the user's language."
    ),
)


class ApiFailure(ToolError):
    """Shown to the model as the tool's error message."""


def _get(path, params=None, raw=False):
    if not API_URL or not API_KEY:
        raise ApiFailure("Set QUALITY_API_URL and QUALITY_API_KEY in the MCP server's environment.")
    query = {k: v for k, v in (params or {}).items() if v not in (None, "")}
    url = f"{API_URL}/{path.lstrip('/')}" + (f"?{urllib.parse.urlencode(query)}" if query else "")
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {API_KEY}",
                                               "User-Agent": "quality-mcp/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            body = resp.read()
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read()).get("error", e.reason)
        except Exception:
            msg = e.reason
        raise ApiFailure(f"API error {e.code}: {msg}") from None
    except urllib.error.URLError as e:
        raise ApiFailure(f"Cannot reach the quality app at {API_URL}: {e.reason}") from None
    return body if raw else json.loads(body)


@server.tool(annotations=READ_ONLY)
def list_branches(active_only: bool = False) -> dict:
    """List branches (id, name, type: sales/production/warehouse/bakery, active), with how many
    evaluations each has and the date of its last evaluation."""
    return _get("branches", {"active": "1" if active_only else None})


@server.tool(annotations=READ_ONLY)
def list_items(location_type: str | None = None, report: str = "quality") -> dict:
    """List the active checklist items (section, full name, short name) and their max score per location
    type. Pass location_type (sales, production, warehouse, bakery) to get only that type's items.
    report: 'quality' (default), 'maintenance' or 'visit'."""
    return _get("items", {"type": location_type, "report": report})


@server.tool(annotations=READ_ONLY)
def list_evaluations(branch_id: int | None = None, date_from: str | None = None, date_to: str | None = None,
                     order: str = "new", limit: int = 50, offset: int = 0, report: str = "quality") -> dict:
    """List reports with score, percent, grade, number of problem items, who made them and where they were saved.
    Filter by branch_id and an inclusive date range (YYYY-MM-DD). order: 'new' (newest first) or 'old'.
    Page with limit (max 500) and offset; 'count' is the total number of matches.
    report: 'quality' (default), 'maintenance' (weekly) or 'visit' (branch visits, rated 1-3)."""
    return _get("evaluations", {"branch": branch_id, "from": date_from, "to": date_to, "order": order,
                                "limit": limit, "offset": offset, "report": report})


@server.tool(annotations=READ_ONLY)
def get_evaluation(evaluation_id: int) -> dict:
    """Full detail of one report: every section and item with its rating (0/1/2, or 1/2/3 on a visit), score and note,
    photo URLs (fetch them with get_photo), general notes, and the edit history (who changed what)."""
    return _get(f"evaluations/{int(evaluation_id)}")


@server.tool(annotations=READ_ONLY)
def visit_report(branch_id: int | None = None, date_from: str | None = None, date_to: str | None = None,
                 report: str = "quality") -> dict:
    """Period report (same as the app's PDF): per branch — number of visits, average/first/last percent and
    change, section percents, and every problem item with status recurring/open/improved, how many times it
    happened and the last note; plus problems shared by several branches. Defaults to this month so far.
    report: 'quality' (default), 'maintenance' or 'visit'."""
    return _get("report", {"branch": branch_id, "from": date_from, "to": date_to, "report": report})


@server.tool(annotations=READ_ONLY)
def list_shifts(date: str | None = None) -> dict:
    """Shifts on one day (YYYY-MM-DD, default today): who is on shift now, shift times, last location (which
    branch, inside it or how far, how many minutes ago), the branches they spent time in, and events."""
    return _get("shifts", {"date": date})


@server.tool(annotations=READ_ONLY)
def list_corrective_actions(branch_id: int | None = None, date_from: str | None = None, date_to: str | None = None,
                            state: str | None = None, report: str | None = None, limit: int = 50,
                            offset: int = 0) -> dict:
    """Corrective actions for problem items (newest report first): cause, immediate / preventive action, owner, due
    date, the review, photo URLs after the fix and any objection to the rating.
    state: 'open', 'accepted', 'rejected' or 'disputed'."""
    return _get("actions", {"branch": branch_id, "from": date_from, "to": date_to, "state": state, "report": report,
                            "limit": limit, "offset": offset})


@server.tool(annotations=READ_ONLY)
def list_supplier_reports(supplier_id: int | None = None, product_id: int | None = None, date_from: str | None = None,
                          date_to: str | None = None, rejected_only: bool = False, limit: int = 50,
                          offset: int = 0) -> dict:
    """Supplier (receiving) evaluations: quantities, rejection % (food safety / quality), reasons; plus a summary
    per supplier."""
    return _get("suppliers/reports", {"supplier": supplier_id, "product": product_id, "from": date_from,
                                      "to": date_to, "rejected": "1" if rejected_only else None, "limit": limit,
                                      "offset": offset})


@server.tool(annotations=READ_ONLY)
def get_supplier_report(report_id: int) -> dict:
    """One supplier evaluation in full, with photo URLs."""
    return _get(f"suppliers/reports/{int(report_id)}")


@server.tool(annotations=READ_ONLY)
def supplier_lists() -> dict:
    """Products, suppliers (contacts) and the rejection reasons / acceptance notes."""
    return _get("suppliers/lists")


@server.tool(annotations=READ_ONLY)
def list_complaints(branch_id: int | None = None, date_from: str | None = None, date_to: str | None = None,
                    type: str | None = None, stage: str | None = None, department: str | None = None,
                    phone: str | None = None, search: str | None = None, limit: int = 100, offset: int = 0) -> dict:
    """Customer complaints (default: the last 30 days) with type, cause, responsible, action, compensation, review,
    feedback and the branch's corrective action; plus counts per stage / branch / type / cause / responsible and
    repeat customers; who pays the compensation (charged_to: dept / branch / driver / agent (the delivery or call-centre employee himself, not in the totals paid) / care), whether it was verified, and
    the food-safety follow-up. stage: 'safety', 'capa', 'feedback',
    'dept' (a department's action), 'root' (the root cause its type asks for) or 'done'."""
    return _get("complaints", {"branch": branch_id, "from": date_from, "to": date_to, "type": type, "stage": stage,
                               "department": department, "phone": phone, "q": search, "limit": limit,
                               "offset": offset})


@server.tool(annotations=READ_ONLY)
def get_complaint(complaint_id: int) -> dict:
    """One complaint in full, with its WhatsApp message, photo URLs and the same customer's earlier complaints."""
    return _get(f"complaints/{int(complaint_id)}")


@server.tool(annotations=READ_ONLY)
def complaint_lists() -> dict:
    """Complaint types with causes and responsibles, departments, channels, actions, replies, compensation."""
    return _get("complaints/lists")


@server.tool(annotations=READ_ONLY)
def visit_plan(week: str | None = None, person_id: int | None = None) -> dict:
    """One week's visit plan (any day of the week, default this week): per person, planned visits and their state.
    `proposed`: the visits the app proposes and nobody added yet (for whoever plans)."""
    return _get("plan", {"week": week, "person": person_id})


@server.tool(annotations=READ_ONLY)
def periodic_reports(kind: str = "weekly", limit: int = 12) -> dict:
    """Weekly reports for management ('weekly') or each branch's monthly report ('monthly'): summaries and settings.
    `pdf` needs the API key, as every address here."""
    return _get("periodic", {"kind": kind, "limit": limit})


@server.tool(annotations=READ_ONLY)
def list_people(include_inactive: bool = False) -> dict:
    """Users: job, branches, permissions, Claude access, last seen; delegations."""
    return _get("people", {"inactive": "1" if include_inactive else None})


@server.tool(annotations=READ_ONLY)
def org_chart() -> dict:
    """The organisation chart: jobs, their permissions and people."""
    return _get("jobs")


@server.tool(annotations=READ_ONLY)
def approval_settings() -> dict:
    """Approval procedure per report: steps, hours, automatic approval, who is told, escalation."""
    return _get("approval-settings")


@server.tool(annotations=READ_ONLY)
def deleted_reports(limit: int = 50, offset: int = 0) -> dict:
    """Reports in the trash: who deleted them and when."""
    return _get("trash", {"limit": limit, "offset": offset})


@server.tool(annotations=READ_ONLY)
def system_log(area: str | None = None, person_id: int | None = None, search: str | None = None,
               date_from: str | None = None, date_to: str | None = None, limit: int = 50, offset: int = 0) -> dict:
    """System log: who changed what in users, permissions, items and settings."""
    return _get("syslog", {"area": area, "person": person_id, "q": search, "from": date_from, "to": date_to,
                           "limit": limit, "offset": offset})


@server.tool(annotations=READ_ONLY)
def sign_ins(kind: str | None = None, username: str | None = None, limit: int = 50) -> dict:
    """Sign-ins with IP and device, blocked addresses and protection settings."""
    return _get("logins", {"kind": kind, "user": username, "limit": limit})


@server.tool(annotations=READ_ONLY)
def server_status(hours: int = 24) -> dict:
    """Server resources now and over the last 6 / 24 / 72 hours."""
    return _get("server", {"hours": hours})


@server.tool(annotations=READ_ONLY)
def list_departments(date_from: str | None = None, date_to: str | None = None) -> dict:
    """Each department (quality, operations, delivery, call centre ...) between two dates (default: this month so far):
    its reports against their targets, the items it answers for in the branches' reports and each branch's level in
    them, its complaints with their compensation, and how many people it has."""
    return _get("departments", {"from": date_from, "to": date_to})


@server.tool(annotations=READ_ONLY)
def department_items(state: str = "open", department_id: int | None = None, limit: int = 50,
                     offset: int = 0) -> dict:
    """Problem items sent to a department to answer, newest first, with the deadline and the answer. sent_for: 'cause'
    (the branch manager's cause type sent it, e.g. maintenance) or 'owned' (the department answers for the item, e.g.
    delivery). state: 'open', 'sent' (waiting for the quality manager's review) or 'done'. You see your own
    department's items; the quality manager sees every department's (filter with department_id)."""
    return _get("department-items", {"state": state, "department": department_id, "limit": limit, "offset": offset})


@server.tool(annotations=READ_ONLY)
def pending_approvals() -> dict:
    """Reports still open in the approval, soonest deadline first: the step each one waits at, whether it's late and
    whether the next step is yours (waiting_on_you); this month's approval numbers; and due_today: the branches whose
    report due today isn't in yet."""
    return _get("approvals")


@server.tool(annotations=READ_ONLY)
def corrective_action_followup(date_from: str | None = None, date_to: str | None = None,
                               report: str = "quality") -> dict:
    """How the corrective actions of the reports between two dates (default: this month so far) were answered: on time,
    late, missed, overdue or waiting, and effect_pct (how many held in the next visits): in total, per branch and per
    branch manager, weakest first."""
    return _get("actions/followup", {"from": date_from, "to": date_to, "report": report})


@server.tool(annotations=READ_ONLY)
def item_analysis(date_from: str | None = None, date_to: str | None = None, report: str = "quality",
                  location_type: str | None = None) -> dict:
    """The checklist items that fail most between two dates (default: the analysis page's period), each per branch and
    per month, and the problems found across many branches with the advice (training, or review the procedure).
    location_type: sales, production, warehouse or bakery."""
    return _get("analysis", {"from": date_from, "to": date_to, "report": report, "type": location_type})


@server.tool(annotations=READ_ONLY)
def item_readings(item_id: int | None = None, date_from: str | None = None, date_to: str | None = None) -> dict:
    """Readings typed in the reports (e.g. a fridge's temperature) against the allowed range, newest first (default:
    the last 30 days of the first reading item; `items` lists them all with their ids)."""
    return _get("readings", {"item": item_id, "from": date_from, "to": date_to})


@server.tool(annotations=READ_ONLY)
def list_targets(report: str = "quality") -> dict:
    """The target percentages set for a report: branch null = every branch, section null = the report's total; the most
    specific one counts."""
    return _get("targets", {"report": report})


@server.tool(annotations=READ_ONLY)
def plan_followup() -> dict:
    """How well each person kept to the visit plan lately (planned, done, on the day, missed), and, if you plan visits,
    the branches that need a visit most and why."""
    return _get("plan/followup")


@server.tool(annotations=READ_ONLY)
def early_warnings() -> dict:
    """Early warnings: branches whose rating dropped (kind 'score': `before` and `now` are average percentages, `span` the
    number of latest visits) or whose complaints rose (kind 'complaints': `before` is the usual number, `now` the number
    in the last `span` days). `open` = still there, `ended` = got better lately."""
    return _get("early-warnings")


@server.tool(annotations=READ_ONLY)
def list_stockouts(date_from: str | None = None, date_to: str | None = None, branch: int | None = None,
                   limit: int = 100, offset: int = 0) -> dict:
    """Products that ran out in the branches. `open_now`: still not available (what the call centre sees). `results`: every
    time one ran out between the dates (default: the last 30 days), newest first, `from` / `to` / `minutes`, and `until`
    (when it is available again by itself; null = until somebody says so); `products`
    and `branches`: how many times and how many minutes in all."""
    return _get("stockouts", {"from": date_from, "to": date_to, "branch": branch, "limit": limit, "offset": offset})


@server.tool(annotations=READ_ONLY)
def list_stoppages(date_from: str | None = None, date_to: str | None = None, place: str | None = None,
                   limit: int = 100, offset: int = 0) -> dict:
    """When the branches and the call centre stopped working. `open_now`: still stopped. `results`: every stoppage that
    started between the dates (default: the last 30 days), newest first, with `place`, `reason`, `note`, `from` / `to` /
    `minutes`; `places` and `reasons`: how many times and how many minutes in all. `place`: a branch id, or «centre» for
    the call centre."""
    return _get("stoppages", {"from": date_from, "to": date_to, "place": place, "limit": limit, "offset": offset})


@server.tool(annotations=READ_ONLY)
def list_bread_orders(day: str | None = None) -> dict:
    """Bread orders the bakery sends to the branches. Default: the orders not delivered yet; `day` (YYYY-MM-DD): the orders
    of that day. Each has `deliver_at`, `deadline`, `closed` (nothing changes any more: this is what is made), `totals` per
    bread and `branches` with their quantities (`usual` = the fixed schedule's, `confirmed_by` = null when untouched)."""
    return _get("bread-orders", {"day": day})


@server.tool(annotations=READ_ONLY)
def list_claims(branch: int | None = None, state: str | None = None, kind: str | None = None, limit: int = 100,
                      offset: int = 0) -> dict:
    """Problems the branches reported («البلاغات»), newest first. `kind`: maintenance, operations or staff (a
    shortage, absence …, for human resources; only some people see these). A claim may wait for approval before its
    `department` gets it. `sent_together`: the number shared by claims the branch sent at once. `state`: approve = waiting for approval,
    info = the opener has to add details, rejected, new = waiting for the department, working, parts = waiting for a
    spare part, fixed = waiting for the branch to confirm, closed; or late, or charge = waiting
    for the quality team's decision. One in full: get_claim. `maintenance_items_in_reports`: the reports' items that wait
    on maintenance too. Also urgency, `repair_by`, `late`, the log, and
    `maintenance_type`: structural work or work inside the branch, once the maintenance manager chose.
    `moved_in_evaluations`: reports where the supervisor confirmed the same problem, so its score counts on the
    department and not on the branch. `counts_on`: the branch or the department the quality team put it on (null: not
    decided yet)."""
    return _get("claims", {"branch": branch, "state": state, "kind": kind, "limit": limit, "offset": offset})


@server.tool(annotations=READ_ONLY)
def list_legal_cases(branch: int | None = None, stage: str | None = None, q: str | None = None, limit: int = 100,
                     offset: int = 0) -> dict:
    """Legal reports written against the branches («المحاضر»), newest first: date, branch, kind, authority, the partial and
    appeal case numbers, the hearing and the rulings of both degrees. `stage`: waiting = no ruling yet, first or second =
    the latest ruling there is. A ruling has its text and either `ending` (no penalty) or `penalties`, each with value and
    unit, or open = no fixed period. `q` searches the case numbers, the kind and the authority."""
    return _get("legal/cases", {"branch": branch, "stage": stage, "q": q, "limit": limit, "offset": offset})


@server.tool(annotations=READ_ONLY)
def get_legal_case(case_id: int) -> dict:
    """One legal report («محضر») in full."""
    return _get(f"legal/cases/{int(case_id)}")


@server.tool(annotations=READ_ONLY)
def app_settings() -> dict:
    """The app's settings as they are now, only the parts you may open: general settings, report types and when they are
    due, cause types and their department, and the alerts (on or off, who gets each one and its text)."""
    return _get("settings")


@server.tool(annotations=READ_ONLY)
def list_saved_reports() -> dict:
    """The reports saved in the report builder («صانع التقارير»): yours and those shared with you."""
    return _get("saved-reports")


@server.tool(annotations=READ_ONLY)
def run_saved_report(report_id: int, date_from: str | None = None, date_to: str | None = None,
                     limit: int = 100, offset: int = 0) -> dict:
    """Work out one saved report now (its own period unless dates are given): its columns, rows and totals."""
    return _get(f"saved-reports/{int(report_id)}", {"from": date_from, "to": date_to, "limit": limit, "offset": offset})


@server.tool(annotations=READ_ONLY)
def deleted_items(limit: int = 50, offset: int = 0) -> dict:
    """Everything deleted other than reports (complaints, users, branches, suppliers, photos ...): what, who deleted
    it and when, and what went with it."""
    return _get("deleted-items", {"limit": limit, "offset": offset})


@server.tool(annotations=READ_ONLY)
def dashboard(date_from: str | None = None, date_to: str | None = None, report: str = "quality",
              branch_id: int | None = None, location_type: str | None = None) -> dict:
    """The app's dashboard for one report between two dates (default: the page's own period): the average against the
    period before and the target, the branches from the weakest, the trend, the weakest items and sections, each branch's
    sections, repeated and company-wide problems, the branches not visited, and the departments' items.
    location_type: sales, production, warehouse or bakery."""
    return _get("dashboard", {"from": date_from, "to": date_to, "report": report, "branch": branch_id,
                              "type": location_type})


@server.tool(annotations=READ_ONLY)
def complaint_dashboard(date_from: str | None = None, date_to: str | None = None,
                        branch_id: int | None = None, by: str | None = None) -> dict:
    """The complaints dashboard between two dates (default: the page's own period): totals against the period before,
    branches from the most complaints, week by week, by_time (hour, part of the day, weekday and date), by type, cause,
    root cause, responsible, department, channel and driver, who paid the compensation, and repeat customers.
    by: 'order' or 'complaint', the time the hours are counted by."""
    return _get("complaints/dashboard", {"from": date_from, "to": date_to, "branch": branch_id, "by": by})


@server.tool(annotations=READ_ONLY)
def get_claim(claim_id: int) -> dict:
    """One reported problem («بلاغ») in full: as in list_claims, with its photo URLs before and after the repair
    (fetch them with get_photo kind='claim'), the department suggested, and whose approval or decision it waits for."""
    return _get(f"claims/{int(claim_id)}")


@server.tool(annotations=READ_ONLY)
def my_team() -> dict:
    """The people under you in the organisation chart: online or not, what they are doing, their branches, and the
    reports each one made this week, per branch."""
    return _get("team")


@server.tool(annotations=READ_ONLY)
def list_substitutes() -> dict:
    """Who takes whose approval steps while they are away (from, to, and whether it is now)."""
    return _get("substitutes")


@server.tool(annotations=READ_ONLY)
def monthly_summaries(month: str | None = None) -> dict:
    """The paragraphs written for the branches' monthly reports («ملخص الشهر») of one month (any day of it, YYYY-MM-DD;
    default the month that ended): the text, who wrote it, and whether it waits for a manager or was approved."""
    return _get("monthly-summaries", {"month": month})


@server.tool(annotations=READ_ONLY)
def app_errors(fixed: bool = False, limit: int = 30, offset: int = 0) -> dict:
    """The app's own faults, the last first: what broke, where in the code, on which page, how many times and the end of
    its details. fixed: the ones marked as fixed instead of the open ones."""
    return _get("errors", {"fixed": "1" if fixed else None, "limit": limit, "offset": offset})


@server.tool(annotations=READ_ONLY)
def my_notifications(unread_only: bool = False, limit: int = 50, offset: int = 0) -> dict:
    """Your own notifications in the app, the last first, with how many are unread. Reading them here doesn't mark them
    as read. `page` is the page each one opens (/critical/<id>/: see get_critical_item)."""
    return _get("notifications", {"unread": "1" if unread_only else None, "limit": limit, "offset": offset})


@server.tool(annotations=READ_ONLY)
def get_critical_item(item_id: int) -> dict:
    """The critical item rated 0 that an alert is about (the id in its page, /critical/<id>/), also before its report is
    approved: the note, the reading and photo URLs (fetch them with get_photo kind='critical')."""
    return _get(f"critical-items/{int(item_id)}")


@server.tool(annotations=READ_ONLY)
def get_photo(photo_id: int, kind: str = "item") -> Image:
    """View a photo by id: kind 'item' (problem photo), 'action' (after a fix), 'supplier', 'complaint', 'claim' (a
    reported problem) or 'critical' (get_critical_item)."""
    path = {"item": "photos", "action": "action-photos", "supplier": "suppliers/photos",
            "complaint": "complaints/photos", "claim": "claims/photos",
            "critical": "critical-items/photos"}.get(kind)
    if not path:
        raise ApiFailure("kind must be 'item', 'action', 'supplier', 'complaint', 'claim' or 'critical'")
    return Image(data=_get(f"{path}/{int(photo_id)}", raw=True), format="jpeg")


if __name__ == "__main__":
    server.run()
