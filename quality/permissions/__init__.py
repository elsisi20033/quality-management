"""Who may do what, one file per part:

- caps.py: the list of permissions (the boxes in the jobs' table) and each built-in job's starting ones
- roles.py: jobs in the organisation chart, and the permissions a person has (`can`)
- scope.py: which branches and reports a person may see or fill in
- pages.py: guarding a page (`require`) and the page a person lands on
- context.py: what every template gets (`perm`, the menu flags, the logo)

Everything is imported here, so the rest of the app keeps writing `from .permissions import can`."""
from .caps import (
    ROLES, ROLE_LABELS, ACTIONS, ACTION_LABELS, REPORT_ACTIONS, AREAS, AREA_LABELS, EXTRAS, LANDINGS,
    LANDING_LABELS, DEFAULT_LANDING, _report_keys, report_cap, matrix_rows, all_caps, admin_caps, FREE_CAPS,
    cap_matrix, caps_summary, CAP_GROUPS, cap_group, _defaults, _rewrite_caps, copy_report_caps, drop_report_caps,
    _forget_types,
)
from .roles import (
    role_of, _roles, forget_roles, roles, role_name, role_caps, role_choices, DEPT_PREFIX, department_choices,
    department_jobs, own_jobs, also_answers, jobs_also_answering, department_family, expand_jobs, descendants, ancestors, managers_of,
    caps_of, _VIEW_AREAS, with_view, can, can_mcp,
)
from .scope import (
    own_branches, own_ids, working_branches, allowed_ids, allowed_branches,
    team_branches, visit_authors, chain_kinds, kinds_seen, branch_kinds_seen, dashboard_scope, scope_reports,
    UNAPPROVED, sees_unapproved, unapproved_hidden, unapproved_q, hide_unapproved, sees_visits, can_fill, sees_report, sees_team_map,
    report_choices, branch_allowed,
)
from .pages import require, may_delete, landing, landing_ok
from .context import (
    SETTINGS_AREAS, _Perm, perm_map, context, _capa_todo, _sees_digests, _sees_monthly, _new_report, ONE_KIND, new_entry,
)
