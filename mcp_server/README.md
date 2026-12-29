# quality-app MCP server (read-only)

Two ways to connect, same tools:
- `quality_mcp.py` — local: runs on your computer and reads the app through its REST API with an API key (below).
- `remote.py` — remote: runs on the server next to Django; people add its `/mcp` link in Claude and sign in (OAuth). Half of its tools are in `remote_more.py`.

Local setup (Claude Desktop / Code):

1. Open **API و MCP** in the app («الإعدادات») and create a key. Anyone allowed to connect Claude (MCP) can make keys for themselves; a key sees only what its user sees in the app, like the remote MCP.
2. `pip install -r requirements.txt` (Python 3.10+).
3. Run with `QUALITY_API_URL=https://<host>:8443/api/v1 QUALITY_API_KEY=qa_... python quality_mcp.py`
   — or register it in Claude; the docs page has copy-paste configs.

Tools: `list_branches`, `list_items`, `list_evaluations`, `get_evaluation` (with approval and corrective actions), `visit_report`, `list_shifts`, `list_corrective_actions`, `list_supplier_reports`, `get_supplier_report`, `supplier_lists`, `visit_plan`, `periodic_reports`, `list_people`, `org_chart`, `approval_settings`, `deleted_reports`, `system_log`, `sign_ins`, `server_status`, `list_complaints`, `get_complaint`, `complaint_lists`, `list_departments`, `department_items`, `pending_approvals`, `corrective_action_followup`, `item_analysis`, `item_readings`, `list_targets`, `plan_followup`, `early_warnings`, `list_claims`, `list_bread_orders`, `list_legal_cases`, `get_legal_case`, `list_stockouts`, `list_stoppages`, `app_settings`, `list_saved_reports`, `run_saved_report`, `deleted_items`, `dashboard`, `complaint_dashboard`, `get_claim`, `my_team`, `list_substitutes`, `monthly_summaries`, `app_errors`, `my_notifications`, `get_critical_item`, `get_photo` (problem, after-fix, supplier, complaint, claim or critical-item photo). The remote MCP also has `monthly_summary_task` and `save_monthly_summary` (the only one that writes). Over the remote MCP each one needs the same permission as its page in the app.
