"""The remote MCP's tools for the departments, the follow-up, the claims, the dashboards and the person's own pages.

remote.py imports this file at its end (it makes the server and `_run`, and has the other tools)."""
from quality import api_more
from remote import READ_ONLY, _run, server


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
async def list_stockouts(date_from: str | None = None, date_to: str | None = None, branch: int | None = None,
                         limit: int = 100, offset: int = 0) -> dict:
    """Products that ran out in the branches. `open_now`: still not available (what the call centre sees). `results`: every
    time one ran out between the dates (default: the last 30 days), newest first, `from` / `to` / `minutes`, and `until`
    (when it is available again by itself; null = until somebody says so); `products`
    and `branches`: how many times and how many minutes in all."""
    return await _run(api_more.data_stockouts, date_from, date_to, branch, limit, offset)


@server.tool(annotations=READ_ONLY)
async def list_stoppages(date_from: str | None = None, date_to: str | None = None, place: str | None = None,
                         limit: int = 100, offset: int = 0) -> dict:
    """When the branches and the call centre stopped working. `open_now`: still stopped. `results`: every stoppage that
    started between the dates (default: the last 30 days), newest first, with `place`, `reason`, `note`, `from` / `to` /
    `minutes`; `places` and `reasons`: how many times and how many minutes in all. `place`: a branch id, or «centre» for
    the call centre."""
    return await _run(api_more.data_stoppages, date_from, date_to, place, limit, offset)


@server.tool(annotations=READ_ONLY)
async def list_bread_orders(day: str | None = None) -> dict:
    """Bread orders the bakery sends to the branches. Default: the orders not delivered yet; `day` (YYYY-MM-DD): the orders
    of that day. Each has `deliver_at`, `deadline`, `closed` (nothing changes any more: this is what is made), `totals` per
    bread and `branches` with their quantities (`usual` = the fixed schedule's, `confirmed_by` = null when untouched)."""
    return await _run(api_more.data_bread_orders, day)


@server.tool(annotations=READ_ONLY)
async def list_claims(branch: int | None = None, state: str | None = None, kind: str | None = None, limit: int = 100,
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
    return await _run(api_more.data_claims, branch, state, kind, limit, offset)


@server.tool(annotations=READ_ONLY)
async def list_legal_cases(branch: int | None = None, stage: str | None = None, q: str | None = None, limit: int = 100,
                           offset: int = 0) -> dict:
    """Legal reports written against the branches («المحاضر»), newest first: date, branch, kind, authority, the partial and
    appeal case numbers, the hearing and the rulings of both degrees. `stage`: waiting = no ruling yet, first or second =
    the latest ruling there is. A ruling has its text and either `ending` (no penalty) or `penalties`, each with value and
    unit, or open = no fixed period. `q` searches the case numbers, the kind and the authority."""
    return await _run(api_more.data_legal_cases, branch, stage, q, limit, offset)


@server.tool(annotations=READ_ONLY)
async def get_legal_case(case_id: int) -> dict:
    """One legal report («محضر») in full."""
    return await _run(api_more.data_legal_case, int(case_id))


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
async def dashboard(date_from: str | None = None, date_to: str | None = None, report: str = "quality",
                    branch_id: int | None = None, location_type: str | None = None) -> dict:
    """The app's dashboard for one report between two dates (default: the page's own period): the average against the
    period before and the target, the branches from the weakest, the trend, the weakest items and sections, each branch's
    sections, repeated and company-wide problems, the branches not visited, and the departments' items.
    location_type: sales, production, warehouse or bakery."""
    return await _run(api_more.data_dashboard, date_from, date_to, report, branch_id, location_type)


@server.tool(annotations=READ_ONLY)
async def complaint_dashboard(date_from: str | None = None, date_to: str | None = None,
                              branch_id: int | None = None, by: str | None = None) -> dict:
    """The complaints dashboard between two dates (default: the page's own period): totals against the period before,
    branches from the most complaints, week by week, by_time (hour, part of the day, weekday and date), by type, cause,
    root cause, responsible, department, channel and driver, who paid the compensation, and repeat customers.
    by: 'order' or 'complaint', the time the hours are counted by."""
    return await _run(api_more.data_complaint_dashboard, date_from, date_to, branch_id, by)


@server.tool(annotations=READ_ONLY)
async def get_claim(claim_id: int) -> dict:
    """One reported problem («بلاغ») in full: as in list_claims, with its photo ids before and after the repair
    (get_photo kind='claim'), the department suggested, and whose approval or decision it waits for."""
    return await _run(api_more.data_claim, int(claim_id), lambda ph: ph.pk)


@server.tool(annotations=READ_ONLY)
async def my_team() -> dict:
    """The people under you in the organisation chart: online or not, what they are doing, their branches, and the
    reports each one made this week, per branch."""
    return await _run(api_more.data_team)


@server.tool(annotations=READ_ONLY)
async def list_substitutes() -> dict:
    """Who takes whose approval steps while they are away (from, to, and whether it is now)."""
    return await _run(api_more.data_substitutes)


@server.tool(annotations=READ_ONLY)
async def monthly_summaries(month: str | None = None) -> dict:
    """The paragraphs written for the branches' monthly reports («ملخص الشهر») of one month (any day of it, YYYY-MM-DD;
    default the month that ended): the text, who wrote it, and whether it waits for a manager or was approved."""
    return await _run(api_more.data_summaries, month)


@server.tool(annotations=READ_ONLY)
async def app_errors(fixed: bool = False, limit: int = 30, offset: int = 0) -> dict:
    """The app's own faults, the last first: what broke, where in the code, on which page, how many times and the end of
    its details. fixed: the ones marked as fixed instead of the open ones."""
    return await _run(api_more.data_errors, fixed, limit, offset)


@server.tool(annotations=READ_ONLY)
async def my_notifications(unread_only: bool = False, limit: int = 50, offset: int = 0) -> dict:
    """Your own notifications in the app, the last first, with how many are unread. Reading them here doesn't mark them
    as read. `page` is the page each one opens (/critical/<id>/: see get_critical_item)."""
    return await _run(api_more.data_notifications, unread_only, limit, offset)


@server.tool(annotations=READ_ONLY)
async def get_critical_item(item_id: int) -> dict:
    """The critical item rated 0 that an alert is about (the id in its page, /critical/<id>/), also before its report is
    approved: the note, the reading and photo ids (get_photo kind='critical')."""
    return await _run(api_more.data_critical_item, int(item_id), lambda ph: ph.pk)
