"""Which part of the API (and the Claude connection, which has the same) gives what each page of the app shows.

Every page of `presence_labels.PAGES` is in one of the two lists: `IN_API` (page → the endpoint's url name) or
`NOT_IN_API` (page → why it isn't there). `test_api_coverage.py` fails when a page is in neither, so a new part of the
app can't stay out of the API and Claude unnoticed."""

IN_API = {
    # reports
    "dashboard": "api_report", "list": "api_evaluations", "capa": "api_actions", "critical_line": "api_evaluation",
    "approvals": "api_approvals", "approval_settings": "api_approval_settings", "cause_types": "api_settings",
    "trash": "api_deleted_items",
    "report_pdf": "api_report", "report_xlsx": "api_report", "plan": "api_plan", "analysis": "api_item_analysis",
    "builder": "api_saved_reports", "builder_xlsx": "api_saved_report", "builder_pdf": "api_saved_report",
    "readings": "api_readings", "early_warnings": "api_early_warnings",
    "claims": "api_claims", "claim_detail": "api_claims", "claim_batch": "api_claims",
    "digests": "api_periodic", "digest_file": "api_periodic", "monthly": "api_periodic",
    "monthly_file": "api_periodic",
    # complaints and suppliers
    "complaints": "api_complaints", "complaint_dashboard": "api_complaints", "complaint_detail": "api_complaint",
    "complaint_settings": "api_complaint_lists", "suppliers": "api_supplier_reports",
    "supplier_detail": "api_supplier_report", "supplier_data": "api_supplier_lists",
    # people and departments
    "users": "api_people", "substitutes": "api_people", "team": "api_people", "org": "api_jobs",
    "department_board": "api_departments", "live_map": "api_shifts",
    # settings
    "setup": "api_items", "general_settings": "api_settings", "alert_settings": "api_settings",
    "early_settings": "api_early_warnings",   # with the warnings, for who may change them
    "claim_settings": "api_claims", "claim_policy": "api_claims",
    "targets": "api_targets", "security": "api_logins", "server": "api_server", "syslog": "api_syslog",
}

FORM = "a form for adding or changing: the API only reads"
OWN = "the person's own page, nothing about the work in it"
NOT_IN_API = {
    "claim_new": FORM, "complaint_new": FORM, "complaint_edit": FORM, "supplier_new": FORM, "supplier_edit": FORM, "user_new": FORM,
    "user_edit": FORM, "job_new": FORM, "job_edit": FORM, "department_new": FORM, "department_edit": FORM,
    "user_share": "sends someone their sign-in details", "invite": OWN, "password_change": OWN,
    "menu_order": OWN,
    "monthly_summaries": "Claude's own tools for it: monthly_summary_task and save_monthly_summary",
    "exports": "files the person asked for: their numbers are in the reports", "export_file": "same as exports",
    "settings": "only links to the settings pages", "notifications": OWN, "notification_kinds": OWN,
    "offline_page": "the visits kept on the person's phone: the same visits are in api_evaluations",
    "errors": "the app's own faults, for whoever repairs it: nothing about the work",
    "help": "a guide", "privacy": "a text", "api_docs": "the API's own page",
}
