"""«البلاغات»: a branch reports a fault to maintenance before anyone visits. Maintenance answers with a date, repairs it,
and the branch confirms. When a supervisor finds the same fault in a visit, its score counts on maintenance and not on
the branch. The settings are in «الإعدادات › البلاغات» (ClaimSettings, ClaimUrgency). One file per part:

- common.py: whether the claims are ready to use, which claims a person sees and what they may do with one
- flow.py: a claim's steps: opened, answered by maintenance, confirmed or sent back by the branch, late
- alert_list.py: the alerts sent and who may get them (quality/alerts/)
- telling.py: finding the people of a claim and telling them
- visits.py: the claims in a report: which ones count, the supervisor's answer, moving the item's score
- others.py: the other open items that wait on maintenance (from the reports)
- form_page.py: opening a claim
- page.py: the list, one claim's page and its buttons, and the card on the dashboard
- setup_page.py: the settings page

Everything is imported here, so the rest of the app writes `claims.visit_claims`."""
from .common import is_missing_department, is_ready, may_open, may_work, visible
from .telling import people, tell
from .flow import confirm, open_claim, reopen, sweep, work
from .visits import CLAIM_FIELD, covering, mark_line, read_answers, visit_claims, visit_start
from .others import open_items
from .form_page import claim_new
from .page import claim_act, claim_delete, claim_detail, claims_list, dashboard_card
from .setup_page import claim_settings
