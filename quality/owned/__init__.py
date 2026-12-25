"""«بنود الإدارات المسؤولة»: items of a report that another department answers for, not the branch (e.g. the delivery
and packaging items of the quality report go to the delivery department).

An item gets its department in «الفروع والبنود» (Item.department; empty = the branch). Then:

1. The branch's percentage leaves it out, and the department gets its own percentage in the same report
   («مستوى خدمة الدليفري»), on the report's page, the department's board and the weekly report.
2. When the report is approved, each problem in such an item goes to the department («بنود الإدارات»), which
   writes the corrective action; the branch manager isn't asked for one.
3. The quality manager accepts or rejects the department's action; a rejected one goes back to the department.
4. A department late with its action is told once (and the copies of «الإدارة اتأخرت»).

Each part can be switched off and its hours changed from «إعدادات الاعتماد» (ApprovalPolicy). One file per part:

- common.py: which lines are the branch's, each department's percentage, giving an item its department
- actions.py: sending the problems to their department, its action, the review and the late alert
- page.py: writing and sending the action, accepting or rejecting it (the list is on «الاعتماد»)
- board.py: each branch's level for a department, for its board and the weekly report
- dashboard.py: the department's parts on «لوحة المتابعة» (its level, its branches, its weakest items)
- moved.py: the problems a claim moved to a department: a list of things to do, with no percentage

Everything is imported here, so the rest of the app writes `from . import owned` and `owned.sync(e)`."""
from .common import branch_lines, in_level, levels, moved_count, report_levels, set_item_department
from .actions import sync, send, accept, reject, deadline, sweep, open_actions
from .page import owned_items, owned_item_send, owned_item_review
from .board import branch_levels
from .dashboard import dashboard_parts
from .moved import dashboard_moved, moved_items, moved_lines
