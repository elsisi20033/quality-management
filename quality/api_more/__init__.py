"""More of the API (/api/v1/...): corrective actions, supplier reports, customer complaints, the visit plan,
weekly / monthly reports, people and jobs, settings, deleted reports, the system log, sign-ins and the server.
One file per part:

- common.py: checking a permission, paging and dates
- actions.py: corrective actions and objections
- suppliers.py: receiving reports and their lists
- complaints.py: customer complaints and their lists
- org_data.py: the visit plan, the weekly / monthly reports, people and jobs
- admin_data.py: approval settings, deleted reports, the system log, sign-ins and the server
- summaries.py: «ملخص الشهر»: what Claude writes for the monthly reports, and saving it (MCP only)
- endpoints.py: the URLs themselves and their OpenAPI description

Everything is imported here, so urls.py keeps writing `api_more.ROUTES`."""
from ..api import ApiError   # the error every function here raises (api_more.ApiError, as before)
from .common import _need, _cap_label, _page, _range
from .actions import action_json, approval_json, ACTION_STATES, data_actions, action_photo_for
from .suppliers import (
    _supplier_reports, _supplier_json, data_supplier_reports, data_supplier_report, supplier_photo_for,
    data_supplier_lists,
)
from .complaints import (
    _complaints, _complaint_json, data_complaints, data_complaint, complaint_photo_for, data_complaint_lists,
)
from .org_data import data_plan, data_periodic, data_people, data_jobs
from .admin_data import data_approval_settings, data_trash, data_syslog, data_logins, data_server
from .summaries import data_summary_task, save_summary
from .endpoints import (
    _b, _u, _abs, _file, actions, action_photo, supplier_reports, supplier_report, supplier_photo, supplier_lists,
    complaints, complaint, complaint_photo, complaint_lists, plan, periodic, people, jobs, approval_settings, trash,
    syslog, logins, server, ROUTES, openapi_paths,
)
