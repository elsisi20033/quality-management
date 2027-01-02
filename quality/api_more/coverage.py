"""Which part of the API (and the Claude connection, which has the same) gives what each page of the app shows.

Every page of `presence_labels.PAGES` is in one of the two lists: `IN_API` (page → the endpoint's url name) or
`NOT_IN_API` (page → why it isn't there). `test_api_coverage.py` fails when a page is in neither, so a new part of the
app can't stay out of the API and Claude unnoticed."""

IN_API = {
    # reports
    "dashboard": "api_dashboard", "dashboard_details": "api_item_analysis", "list": "api_evaluations", "capa": "api_actions", "critical_line": "api_critical_item",
    "approvals": "api_approvals", "approval_settings": "api_approval_settings", "cause_types": "api_settings",
    "trash": "api_deleted_items",
    "report_pdf": "api_report", "report_xlsx": "api_report", "plan": "api_plan", "analysis": "api_item_analysis",
    "builder": "api_saved_reports", "builder_xlsx": "api_saved_report", "builder_pdf": "api_saved_report",
    "readings": "api_readings", "early_warnings": "api_early_warnings",
    "stoppages": "api_stoppages", "stoppage_settings": "api_stoppages",
    "stockouts": "api_stockouts", "stockout_settings": "api_stockouts",
    "claims": "api_claims", "claim_detail": "api_claim", "claim_batch": "api_claims", "maint": "api_claims", "maint_pdf": "api_claims",
    "bakery": "api_bread_orders", "bakery_make": "api_bread_orders", "bakery_pdf": "api_bread_orders", "bakery_settings": "api_bread_orders",
    "bakery_schedule": "api_bread_orders",
    "digests": "api_periodic", "digest_file": "api_weekly_file", "monthly": "api_periodic",
    "monthly_file": "api_monthly_file", "monthly_summaries": "api_monthly_summaries",
    # complaints and suppliers
    "complaints": "api_complaints", "complaint_dashboard": "api_complaint_dashboard", "complaint_detail": "api_complaint",
    "complaint_settings": "api_complaint_lists", "suppliers": "api_supplier_reports",
    "supplier_detail": "api_supplier_report", "supplier_data": "api_supplier_lists",
    # legal affairs
    "legal": "api_legal_cases", "legal_detail": "api_legal_case", "legal_settings": "api_legal_cases",
    # people and departments
    "users": "api_people", "substitutes": "api_substitutes", "team": "api_team", "org": "api_jobs",
    "department_board": "api_departments", "live_map": "api_shifts",
    # settings
    "setup": "api_items", "general_settings": "api_settings", "alert_settings": "api_settings",
    "early_settings": "api_early_warnings",   # with the warnings, for who may change them
    "absent_settings": "api_team",   # with the team, for who may change them
    "claim_settings": "api_claims", "claim_policy": "api_claims",
    "targets": "api_targets", "security": "api_logins", "server": "api_server", "syslog": "api_syslog",
    "errors": "api_errors",
    # the person's own
    "notifications": "api_notifications",
}

FORM = "a form for adding or changing: the API only reads"
OWN = "the person's own page, nothing about the work in it"
NOT_IN_API = {
    "claim_new": FORM, "stoppage_edit": FORM, "complaint_new": FORM, "complaint_edit": FORM, "supplier_new": FORM, "supplier_edit": FORM, "legal_new": FORM, "legal_edit": FORM, "user_new": FORM,
    "user_edit": FORM, "job_new": FORM, "job_edit": FORM, "department_new": FORM, "department_edit": FORM,
    "user_share": "sends someone their sign-in details", "invite": OWN, "password_change": OWN,
    "passkeys": OWN, "menu_order": OWN,
    "exports": "files the person asked for: their numbers are in the reports", "export_file": "same as exports",
    "quick_search": "a way to the other pages: what it finds is in their own endpoints",
    "hr_settings": "the key of the HR system and which branch is which: its employees are in its own API",
    "spelling_settings": "the AI services' keys and how they are used: nothing about the work",
    "settings": "only links to the settings pages", "notification_kinds": OWN,
    "offline_page": "the visits kept on the person's phone: the same visits are in api_evaluations",
    "help": "a guide", "guides": "videos that explain the app: watched in it",
    "guide_settings": "which explainer video is for whom: nothing about the work", "guide_new": FORM, "guide_edit": FORM,
    "guide_watched": "who watched an explainer video: nothing about the work", "privacy": "a text", "api_docs": "the API's own page",
}
