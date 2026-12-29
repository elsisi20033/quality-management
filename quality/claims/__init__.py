"""«البلاغات»: a branch reports a problem before anyone visits. A claim is about maintenance, operations
or staff. It waits for whoever approves its kind, who sends it to its department: maintenance, human resources, or the
one they pick for operations (production, the warehouse, purchasing …). An urgent maintenance claim doesn't wait. The department answers with a date and solves it, and the branch confirms.
Meanwhile the quality team decides which item it affects and who its score counts on. When a supervisor finds the
same problem in a visit, its score counts on whoever they chose. The settings are in «الإعدادات › البلاغات» (ClaimSettings, ClaimUrgency). One file per part:

- common.py: whether the claims are ready to use, which claims a person sees and what they may do with one
- staff.py: who sees a staff claim (fewer people than the others)
- who_agrees.py: who may approve a claim
- approval.py: the approver's steps on a claim: send it to a department, ask for details, refuse
- who_charges.py: who decides the item and who the score counts on, and which claims wait for that
- charge.py: that decision
- charge_form.py: what the form of that decision shows
- suggest.py: the items it suggests first
- flow.py: the steps of every claim: opened, answered by its department, confirmed or sent back by the branch, late
- alert_list.py: the alerts sent and who may get them (quality/alerts/)
- telling.py: finding the people of a claim and telling them
- visits.py: the claims in a report: which ones count, the supervisor's answer, moving the item's score
- others.py: the other open items that wait on maintenance (from the reports)
- form_page.py: opening a claim, or several together
- form_problem.py: reading one problem of that form
- batch_page.py: the page of claims sent together, and approving several at once
- buttons.py: the buttons of a claim's page
- page.py: the list, one claim's page, and the card on the dashboard
- setup_page.py: the settings page
- policy_page.py: the steps of each kind of claim (its approval, late, the branch's word)

Everything is imported here, so the rest of the app writes `claims.visit_claims`."""
from .common import (charge_id, departments_for, handler_id, is_missing_department, may_confirm, may_open, may_work, ready_kinds, route_departments,
                     visible, workable)
from .who_agrees import approvers, may_approve
from .who_charges import chargers, may_charge, waits_for_quality
from .telling import people, tell
from .flow import confirm, open_batch, open_claim, reopen, sweep, work
from .approval import add_details, ask_details, give_back, refuse, route
from .charge import decide
from .visits import CLAIM_FIELD, by_item, covering, left_on_branch, mark_line, read_answers, visit_claims, visit_start
from .others import open_actions, open_items
from .form_page import claim_new
from .buttons import claim_act
from .batch_page import claim_batch, claim_batch_act, waiting
from .page import claim_delete, claim_detail, claims_list, dashboard_card
from .setup_page import claim_settings
from .policy_page import claim_policy
