"""«البلاغات»: a branch reports a problem before anyone visits. A maintenance claim goes straight to maintenance. An
operations claim goes to the manager of whoever opened it, who sends it to a department (production, the warehouse,
purchasing …). The department answers with a date and solves it, and the branch confirms. When a supervisor finds the
same problem in a visit, its score counts on that department and not on the branch. The settings are in «الإعدادات › البلاغات» (ClaimSettings, ClaimUrgency). One file per part:

- common.py: whether the claims are ready to use, which claims a person sees and what they may do with one
- managers.py: whose agreement an operations claim needs
- approval.py: the manager's steps on an operations claim: send it to a department, ask for details, refuse
- flow.py: the steps of every claim: opened, answered by its department, confirmed or sent back by the branch, late
- alert_list.py: the alerts sent and who may get them (quality/alerts/)
- telling.py: finding the people of a claim and telling them
- visits.py: the claims in a report: which ones count, the supervisor's answer, moving the item's score
- others.py: the other open items that wait on maintenance (from the reports)
- form_page.py: opening a claim
- buttons.py: the buttons of a claim's page
- page.py: the list, one claim's page, and the card on the dashboard
- setup_page.py: the settings page

Everything is imported here, so the rest of the app writes `claims.visit_claims`."""
from .common import (handler_id, is_missing_department, may_confirm, may_open, may_work, ready_kinds, route_departments,
                     visible, workable)
from .managers import approvers, may_approve
from .telling import people, tell
from .flow import confirm, open_claim, reopen, sweep, work
from .approval import add_details, ask_details, give_back, refuse, route
from .visits import CLAIM_FIELD, covering, mark_line, read_answers, visit_claims, visit_start
from .others import open_items
from .form_page import claim_new
from .buttons import claim_act
from .page import claim_delete, claim_detail, claims_list, dashboard_card
from .setup_page import claim_settings
