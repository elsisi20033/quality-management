"""Remote MCP server (Streamable HTTP + OAuth) — the "add a link in Claude" way.

Served at https://<public host>:8443/mcp (Tailscale Funnel routes /mcp here, everything else to Django).
People add that link as a custom connector in Claude, log in with their app account and click
"Allow"; only users with MCP permission can connect, and each one sees only their own branches.
Read-only, except save_monthly_summary (the paragraph Claude writes for a branch's monthly report). The OAuth server
lives in Django (quality/oauth.py); this process only verifies tokens.

Run (systemd unit deploy/quality-mcp.service):
    .venv/bin/uvicorn --app-dir mcp_server remote:app --host 127.0.0.1 --port 8001
"""
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402

django.setup()

from asgiref.sync import sync_to_async  # noqa: E402
from django.contrib.auth import get_user_model  # noqa: E402
from django.db import close_old_connections  # noqa: E402
from mcp.server.auth.middleware.auth_context import get_access_token  # noqa: E402
from mcp.server.auth.provider import AccessToken  # noqa: E402
from mcp.server.auth.settings import AuthSettings  # noqa: E402
from mcp.server.mcpserver import Image, MCPServer  # noqa: E402
from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402
from mcp.server.transport_security import TransportSecuritySettings  # noqa: E402
from mcp_types import ToolAnnotations  # noqa: E402

import limits  # noqa: E402
from quality import api, api_more, oauth  # noqa: E402
from quality.permissions import allowed_branches  # noqa: E402

READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
# the one tool that writes: it keeps a paragraph, and writing it again replaces it
WRITES = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False)
ISSUER, RESOURCE = oauth.issuer(), oauth.resource_url()


class DbTokenVerifier:
    """Access tokens issued by quality/oauth.py, checked against the database on every request."""

    async def verify_token(self, token: str) -> AccessToken | None:
        tok, user = await sync_to_async(oauth.user_for_access_token)(token)
        if not user:
            return None
        return AccessToken(token=token, client_id=tok.client.client_id, scopes=tok.scope.split() or [oauth.SCOPE],
                           expires_at=int(tok.access_expires_at.timestamp()), resource=tok.resource or RESOURCE,
                           subject=str(user.pk))


server = MCPServer(
    name="quality-app",
    title="إدارة الجودة",
    version="1.0.0",
    instructions=(
        "Read-only access to the quality-management system, limited to what the signed-in user sees in the "
        "app. Three kinds of report (the `report` argument): 'quality' (quality evaluations, one per branch per "
        "day plus one night visit), 'maintenance' (weekly maintenance report, one per branch per week) and "
        "'visit' (branch visits by branch / operations managers, unrelated to quality, one per person per branch "
        "per day). Reports added in the "
        "app have keys like 'r4' (each report's `report` and `report_label` name it); a checklist report is rated "
        "1 = done, 0 = not done. Quality and "
        "maintenance ratings: 2 = compliant (full score), 1 = partial (half), 0 = non-compliant. Visit ratings: "
        "3 = excellent, 2 = acceptable, 1 = weak (score = rating / 3). Items can also have their own scale: "
        "score = rating / out_of, `rating_label` names the option and `problem` marks a fault. Grades (`grade`: good / mid / bad) follow the app's general settings (at first good >= 90%, mid >= 75%). "
        "Problem status: recurring (2+ visits and still there), open (first time), improved (no longer a "
        "problem in the latest visit). Each report says where the phone was when it was saved (place: inside the branch or how "
        "far). list_shifts shows the shifts of the people under the user in the organisation chart. "
        "Beyond the reports: corrective actions and objections to a rating (list_corrective_actions, and per item "
        "in get_evaluation), supplier / receiving evaluations (list_supplier_reports), customer complaints from the branches "
        "(list_complaints, get_complaint, complaint_lists), the visit plan (visit_plan), "
        "the weekly and monthly reports (periodic_reports), people and jobs (list_people, org_chart), the approval "
        "settings, deleted reports and other deleted things, the system log and sign-ins, and the server's resources. "
        "Following up: pending_approvals, corrective_action_followup, plan_followup, early_warnings, list_claims, item_analysis, item_readings "
        "and list_targets; departments: list_departments and department_items (an item with a `department` is that "
        "department's, not in the branch's percentage: see department_levels); the report builder's saved reports "
        "(list_saved_reports, run_saved_report); and app_settings. "
        "One tool writes: save_monthly_summary keeps the paragraph written for a branch's monthly report "
        "(see monthly_summary_task for what to write). Each needs the same "
        "permission as its page in the app; without it the tool says which permission is missing. Dates are "
        "YYYY-MM-DD. Data is in Arabic; answer in the user's language."
    ),
    token_verifier=DbTokenVerifier(),
    auth=AuthSettings(issuer_url=ISSUER, resource_server_url=RESOURCE, required_scopes=[oauth.SCOPE],
                      validate_token_resource=True),
)


def _user():
    """The signed-in user (re-read on every call, so permission changes apply at once)."""
    tok = get_access_token()
    user = get_user_model().objects.filter(pk=int(tok.subject), is_active=True).first() if tok else None
    if not user:
        raise ToolError("Not signed in.")
    return user


def _plain(data):
    return json.loads(json.dumps(data, ensure_ascii=False, default=api._jsonable))


_threads = ThreadPoolExecutor(4, thread_name_prefix="tool")   # one big question doesn't hold everybody else's


async def _in_thread(fn, *args, **kwargs):
    """fn(the user's branches, …, user=the user) in a thread of its own, within the person's limit per minute."""
    token = get_access_token()

    def call():
        close_old_connections()
        try:
            if not limits.allow(token.subject if token else ""):
                raise ToolError("Too many requests in a minute; wait a little and try again.")
            user = _user()
            return fn(allowed_branches(user), *args, user=user, **kwargs)
        except api.ApiError as e:
            raise ToolError(e.message) from None
        finally:
            close_old_connections()
    return await sync_to_async(call, thread_sensitive=False, executor=_threads)()


async def _run(fn, *args, **kwargs):
    return await _in_thread(lambda *a, **k: _plain(fn(*a, **k)), *args, **kwargs)


@server.tool(annotations=READ_ONLY)
async def list_branches(active_only: bool = False) -> dict:
    """List the branches you can see (id, name, type: sales/production/warehouse/bakery, active), with how many
    evaluations each has and the date of its last evaluation."""
    return await _run(api.data_branches, active_only)


@server.tool(annotations=READ_ONLY)
async def list_items(location_type: str | None = None, report: str = "quality") -> dict:
    """List the active checklist items (section, full name, short name) and their max score per location type.
    Pass location_type (sales, production, warehouse, bakery) to get only that type's items.
    report: 'quality' (the quality evaluation, default), 'maintenance' (the weekly maintenance report) or 'visit'
    (branch visits by branch / operations managers, rated 1-3)."""
    return await _run(lambda _branches, t, r, user: api.data_items(t, r, user=user), location_type, report)


@server.tool(annotations=READ_ONLY)
async def list_evaluations(branch_id: int | None = None, date_from: str | None = None, date_to: str | None = None,
                           order: str = "new", limit: int = 50, offset: int = 0, report: str = "quality") -> dict:
    """List reports with score, percent, grade, number of problem items, who made them and where the phone was
    when they were saved (place). Filter by branch_id and an inclusive date range (YYYY-MM-DD).
    order: 'new' (newest first) or 'old'. Page with limit (max 500) and offset; 'count' is the total number.
    report: 'quality' (default), 'maintenance' (weekly maintenance reports, one per branch per week) or 'visit'
    (branch visits by branch / operations managers, rated 1-3; you see your own and your team's), or the key of a
    report added in the app (e.g. 'r4')."""
    return await _run(api.data_evaluations, branch_id, date_from, date_to, order, limit, offset, report)


@server.tool(annotations=READ_ONLY)
async def get_evaluation(evaluation_id: int) -> dict:
    """Full detail of one report: every section and item with its rating (0/1/2, or 1/2/3 on a branch visit: see
    out_of), score and note, photo ids (view them with get_photo), general notes, where it was saved (place), the
    edit history (who changed what; null without that permission), the approval (approval_detail: who approved, rejections, deadlines) and, on a
    problem item, its corrective_action (cause, immediate and preventive action, owner, due date, the review and
    any objection to the rating; its photos_after_fix ids open with get_photo(kind='action'))."""
    return await _run(api.data_evaluation, int(evaluation_id), lambda ph: ph.pk)


@server.tool(annotations=READ_ONLY)
async def visit_report(branch_id: int | None = None, date_from: str | None = None, date_to: str | None = None,
                       report: str = "quality") -> dict:
    """Period report (same as the app's PDF): per branch — number of visits, average/first/last percent and change,
    section percents, and every problem item with status recurring/open/improved, how many times it happened and
    the last note; plus problems shared by several branches. Defaults to this month so far.
    report: 'quality' (default), 'maintenance' (weekly maintenance reports), 'visit' (branch visits) or the key of a
    report added in the app (e.g. 'r4')."""
    return await _run(api.data_report, branch_id, date_from, date_to, report)


@server.tool(annotations=READ_ONLY)
async def list_shifts(date: str | None = None) -> dict:
    """Shifts of the people under you in the organisation chart on one day (YYYY-MM-DD, default today): who is
    on shift now, their shift times, last location (which branch, inside it or how far, how many minutes ago),
    the branches they spent time in, and start / end / report-saved events. Empty if no one is under you."""
    return await _run(api.data_shifts, date)


@server.tool(annotations=READ_ONLY)
async def list_corrective_actions(branch_id: int | None = None, date_from: str | None = None,
                                  date_to: str | None = None, state: str | None = None, report: str | None = None,
                                  limit: int = 50, offset: int = 0) -> dict:
    """Corrective actions written by branch managers for problem items (newest report first): the item, its rating
    and note, cause, immediate and preventive action, owner, due date, the reviewer's decision, photo ids after the
    fix (get_photo kind='action') and any objection to the item's rating with its photos and outcome. `answer` says how
    the branch answered: 'action', 'dept' (put on another department, with the reasons: put_on_department) or 'dispute'.
    state: 'open' (not reviewed yet), 'accepted', 'rejected' or 'disputed'. Filter by branch, report date and report."""
    return await _run(api_more.data_actions, branch_id, date_from, date_to, state, limit, offset, report)


@server.tool(annotations=READ_ONLY)
async def list_supplier_reports(supplier_id: int | None = None, product_id: int | None = None,
                                date_from: str | None = None, date_to: str | None = None,
                                rejected_only: bool = False, limit: int = 50, offset: int = 0) -> dict:
    """Supplier (receiving) evaluations: product, supplier, total / accepted / rejected quantity, rejection % for food
    safety and for quality, the reasons ticked, acceptance notes and who made them; plus, for the same filter, a
    summary per supplier (rejection %, top reasons) and the reasons given most. Ids come from supplier_lists."""
    return await _run(api_more.data_supplier_reports, supplier_id, product_id, date_from, date_to, rejected_only,
                      limit, offset)


@server.tool(annotations=READ_ONLY)
async def get_supplier_report(report_id: int) -> dict:
    """One supplier (receiving) evaluation in full, with photo ids (get_photo kind='supplier')."""
    return await _run(api_more.data_supplier_report, int(report_id), lambda ph: ph.pk)


@server.tool(annotations=READ_ONLY)
async def supplier_lists() -> dict:
    """Products (unit), suppliers (and their contacts, with the permission) and the rejection reasons / acceptance
    notes kept in the settings."""
    return await _run(api_more.data_supplier_lists)


@server.tool(annotations=READ_ONLY)
async def list_complaints(branch_id: int | None = None, date_from: str | None = None, date_to: str | None = None,
                          type: str | None = None, stage: str | None = None, department: str | None = None,
                          phone: str | None = None, search: str | None = None, limit: int = 100,
                          offset: int = 0) -> dict:
    """Customer complaints (default: the last 30 days), newest first: branch, customer, order channel, problem type
    and cause, who is responsible and their department, the action taken, the customer's reply, compensation and its
    cost and who pays it (charged_to: the department's cost centre 'dept', a 'branch', or customer satisfaction
    'care' — an unverified complaint), the customer feedback, the food-safety follow-up by
    the quality supervisors and the branch's corrective action. Plus, for the same filter,
    counts per stage, branch, type, cause, responsible and department, the compensation paid and repeat customers.
    stage: 'safety' (waiting for a quality supervisor), 'capa' (waiting for the branch's corrective action),
    'feedback' or 'done'. type / department
    are names as in complaint_lists; search looks in the details, customer name and notes."""
    return await _run(api_more.data_complaints, branch_id, date_from, date_to, type, stage, department, phone,
                      search, limit, offset)


@server.tool(annotations=READ_ONLY)
async def get_complaint(complaint_id: int) -> dict:
    """One complaint in full, with its WhatsApp message, photo ids (get_photo kind='complaint') and the customer's
    other complaints."""
    return await _run(api_more.data_complaint, int(complaint_id), lambda ph: ph.pk)


@server.tool(annotations=READ_ONLY)
async def complaint_lists() -> dict:
    """The complaint lists kept in «إعدادات الشكاوى»: problem types with their causes and allowed responsibles,
    responsibles and their department, departments and the jobs they notify, and the order channels, actions,
    customer replies, compensation types, final statuses and feedback results."""
    return await _run(api_more.data_complaint_lists)


@server.tool(annotations=READ_ONLY)
async def visit_plan(week: str | None = None, person_id: int | None = None) -> dict:
    """The visit plan of one week (Saturday to Friday; pass any day of it, default this week): per person, each
    planned visit (day, branch, report) and its state (done, done late, missed, today, planned). Managers see the
    people they plan for, everyone else their own plan."""
    return await _run(api_more.data_plan, week, person_id)


@server.tool(annotations=READ_ONLY)
async def periodic_reports(kind: str = "weekly", limit: int = 12) -> dict:
    """The reports the system makes on schedule: kind 'weekly' (the weekly report for management) or 'monthly'
    (each branch's monthly report): the last `limit` weeks / months with their summary numbers, and the settings
    (when they're made and who gets them) for whoever may change them."""
    return await _run(api_more.data_periodic, kind, limit)


@server.tool(annotations=READ_ONLY)
async def monthly_summary_task(month: str | None = None) -> dict:
    """What to write for «ملخص الشهر», the paragraph at the top of each branch's monthly report: the mode (review =
    a manager approves it first, auto = it goes in at once, off = nothing is taken), the instructions to follow,
    the month (the one that ended unless `month` YYYY-MM-DD is given) and its branches, each with what is already
    written. Read each branch's month with the other tools, then call save_monthly_summary once per branch."""
    return await _run(api_more.data_summary_task, month)


@server.tool(annotations=WRITES)
async def save_monthly_summary(branch_id: int, text: str, month: str | None = None) -> dict:
    """Keep the paragraph written for one branch's monthly report (Arabic, following the instructions of
    monthly_summary_task). `month`: any day of the month, YYYY-MM-DD (the month that ended when left out). Writing
    it again replaces it. Says whether it waits for a manager's approval or went in the report."""
    if oauth.WRITE_SCOPE not in get_access_token().scopes:
        raise ToolError("This connection may only read. Disconnect it in Claude, connect again and tick «يكتب كمان "
                        "ملخص الشهر» on the page of the app.")
    return await _run(api_more.save_summary, branch_id, text, month)


@server.tool(annotations=READ_ONLY)
async def list_people(include_inactive: bool = False) -> dict:
    """The users: job, branches, a summary of their permissions, whether they may connect Claude, last seen and
    what they were doing; plus who stands in for whom (delegations)."""
    return await _run(api_more.data_people, include_inactive)


@server.tool(annotations=READ_ONLY)
async def org_chart() -> dict:
    """The organisation chart: each job (parents first, `depth` = level), what it may do and who is in it."""
    return await _run(api_more.data_jobs)


@server.tool(annotations=READ_ONLY)
async def approval_settings() -> dict:
    """How approval works per report: which steps are on, the hours for each step, automatic approval, who is told
    at each step and when it escalates (and to whom)."""
    return await _run(api_more.data_approval_settings)


@server.tool(annotations=READ_ONLY)
async def deleted_reports(limit: int = 50, offset: int = 0) -> dict:
    """Reports moved to the trash: date, report, branch, who made it, who deleted it and when."""
    return await _run(api_more.data_trash, limit, offset)


@server.tool(annotations=READ_ONLY)
async def system_log(area: str | None = None, person_id: int | None = None, search: str | None = None,
                     date_from: str | None = None, date_to: str | None = None, limit: int = 50,
                     offset: int = 0) -> dict:
    """The system log, newest first: who added, changed, deleted or restored what (users, permissions, jobs,
    items, branches, settings ...), with the fields changed. Filter by area, person (user id), text, dates."""
    return await _run(api_more.data_syslog, area, person_id, search, date_from, date_to, limit, offset)


@server.tool(annotations=READ_ONLY)
async def sign_ins(kind: str | None = None, username: str | None = None, limit: int = 50) -> dict:
    """Sign-ins, newest first: who, when, from which IP and device, new devices, wrong passwords and blocked bots;
    the addresses blocked now and the protection settings."""
    return await _run(api_more.data_logins, kind, username, limit)


@server.tool(annotations=READ_ONLY)
async def server_status(hours: int = 24) -> dict:
    """The server: CPU, memory, disks, temperature, services and backups now, and the average / peak of each over
    the last `hours` (6, 24 or 72)."""
    return await _run(api_more.data_server, hours)


@server.tool(annotations=READ_ONLY)
async def list_departments(date_from: str | None = None, date_to: str | None = None) -> dict:
    """Each department (quality, operations, delivery, call centre ...) between two dates (default: this month so far):
    its reports against their targets, the items it answers for in the branches' reports and each branch's level in
    them, its complaints with their compensation, and how many people it has."""
    return await _run(api_more.data_departments, date_from, date_to)


@server.tool(annotations=READ_ONLY)
async def department_items(state: str = "open", department_id: int | None = None, limit: int = 50,
                           offset: int = 0) -> dict:
    """Problem items sent to a department to answer, newest first, with the deadline and the answer. sent_for: 'cause'
    (the branch manager's cause type or choice sent it, e.g. maintenance) or 'owned' (the department answers for the item, e.g.
    delivery). state: 'open', 'sent' (waiting for the quality manager's review) or 'done'. You see your own
    department's items; the quality manager sees every department's (filter with department_id)."""
    return await _run(api_more.data_department_items, state, department_id, limit, offset)


@server.tool(annotations=READ_ONLY)
async def pending_approvals() -> dict:
    """Reports still open in the approval, soonest deadline first: the step each one waits at, whether it's late and
    whether the next step is yours (waiting_on_you); this month's approval numbers; and due_today: the branches whose
    report due today isn't in yet."""
    return await _run(api_more.data_approvals)


@server.tool(annotations=READ_ONLY)
async def corrective_action_followup(date_from: str | None = None, date_to: str | None = None,
                                     report: str = "quality") -> dict:
    """How the corrective actions of the reports between two dates (default: this month so far) were answered: on time,
    late, missed, overdue or waiting, and effect_pct (how many held in the next visits): in total, per branch and per
    branch manager, weakest first."""
    return await _run(api_more.data_action_followup, date_from, date_to, report)


@server.tool(annotations=READ_ONLY)
async def item_analysis(date_from: str | None = None, date_to: str | None = None, report: str = "quality",
                        location_type: str | None = None) -> dict:
    """The checklist items that fail most between two dates (default: the analysis page's period), each per branch and
    per month, and the problems found across many branches with the advice (training, or review the procedure).
    location_type: sales, production, warehouse or bakery."""
    return await _run(api_more.data_item_analysis, date_from, date_to, report, location_type)


@server.tool(annotations=READ_ONLY)
async def item_readings(item_id: int | None = None, date_from: str | None = None, date_to: str | None = None) -> dict:
    """Readings typed in the reports (e.g. a fridge's temperature) against the allowed range, newest first (default:
    the last 30 days of the first reading item; `items` lists them all with their ids)."""
    return await _run(api_more.data_readings, item_id, date_from, date_to)


@server.tool(annotations=READ_ONLY)
async def list_targets(report: str = "quality") -> dict:
    """The target percentages set for a report: branch null = every branch, section null = the report's total; the most
    specific one counts."""
    return await _run(api_more.data_targets, report)


@server.tool(annotations=READ_ONLY)
async def plan_followup() -> dict:
    """How well each person kept to the visit plan lately (planned, done, on the day, missed), and, if you plan visits,
    the branches that need a visit most and why."""
    return await _run(api_more.data_plan_followup)


@server.tool(annotations=READ_ONLY)
async def early_warnings() -> dict:
    """Early warnings: branches whose rating dropped (kind 'score': `before` and `now` are average percentages, `span` the
    number of latest visits) or whose complaints rose (kind 'complaints': `before` is the usual number, `now` the number
    in the last `span` days). `open` = still there, `ended` = got better lately."""
    return await _run(api_more.data_early_warnings)


@server.tool(annotations=READ_ONLY)
async def list_claims(branch: int | None = None, state: str | None = None, kind: str | None = None, limit: int = 100,
                      offset: int = 0) -> dict:
    """Problems the branches reported («البلاغات»), newest first. `kind`: maintenance, operations or staff (a
    shortage, absence …, for human resources; only some people see these). A claim may wait for approval before its
    `department` gets it. `sent_together`: the number shared by claims the branch sent at once. `state`: approve = waiting for approval,
    info = the opener has to add details, rejected, new = waiting for the department, working, parts = waiting for a
    spare part, fixed = waiting for the branch to confirm, closed. Also urgency, `repair_by`, `late`, the log, and
    `moved_in_evaluations`: reports where the supervisor confirmed the same problem, so its score counts on the
    department and not on the branch. `counts_on`: the branch or the department the quality team put it on (null: not
    decided yet)."""
    return await _run(api_more.data_claims, branch, state, kind, limit, offset)


@server.tool(annotations=READ_ONLY)
async def app_settings() -> dict:
    """The app's settings as they are now, only the parts you may open: general settings, report types and when they are
    due, cause types and their department, and the alerts (on or off, who gets each one and its text)."""
    return await _run(api_more.data_settings)


@server.tool(annotations=READ_ONLY)
async def list_saved_reports() -> dict:
    """The reports saved in the report builder («صانع التقارير»): yours and those shared with you."""
    return await _run(api_more.data_saved_reports)


@server.tool(annotations=READ_ONLY)
async def run_saved_report(report_id: int, date_from: str | None = None, date_to: str | None = None,
                           limit: int = 100, offset: int = 0) -> dict:
    """Work out one saved report now (its own period unless dates are given): its columns, rows and totals."""
    return await _run(api_more.data_saved_report, int(report_id), date_from, date_to, limit, offset)


@server.tool(annotations=READ_ONLY)
async def deleted_items(limit: int = 50, offset: int = 0) -> dict:
    """Everything deleted other than reports (complaints, users, branches, suppliers, photos ...): what, who deleted
    it and when, and what went with it."""
    return await _run(api_more.data_deleted_items, limit, offset)


@server.tool(annotations=READ_ONLY)
async def get_photo(photo_id: int, kind: str = "item") -> Image:
    """View a photo by id. kind 'item' (default): a problem photo, ids listed under each item in get_evaluation;
    'action': a photo after the fix in a corrective action; 'supplier': a supplier evaluation photo; 'complaint': a
    customer complaint photo (ids in get_complaint)."""
    find = {"item": api.photo_for, "action": api_more.action_photo_for, "supplier": api_more.supplier_photo_for,
            "complaint": api_more.complaint_photo_for}

    def read(branches, user):
        p = find[kind](branches, int(photo_id), user=user)
        try:
            with p.image.open("rb") as f:
                return f.read()
        except FileNotFoundError:
            raise ToolError(f"photo {photo_id} file is missing") from None

    if kind not in find:
        raise ToolError("kind must be 'item', 'action', 'supplier' or 'complaint'")
    return Image(data=await _in_thread(read), format="jpeg")


_host = ISSUER.split("://", 1)[-1].split(":")[0]  # public hostname; reachable on :443 and the older :8443
app = limits.BlockedNetworks(server.streamable_http_app(
    streamable_http_path="/mcp",
    stateless_http=True,
    json_response=True,
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[_host, f"{_host}:*", "127.0.0.1:*", "localhost:*"],
        allowed_origins=[ISSUER, "https://claude.ai", "https://claude.com", "http://localhost:*",
                         "http://127.0.0.1:*"],
    ),
))
