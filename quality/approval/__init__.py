"""The approval pages: approving a report, writing and reviewing the corrective action, the «الاعتماد» page with
its follow-up board, and «إعدادات الاعتماد». The steps themselves are in workflow/. One file per part:

- decide.py: approving / rejecting a report
- stages.py: the stages bar on the report page (sent, approved, corrective action, operations, closed)
- capa_page.py: the corrective action page: writing it, objecting to a rating (and rejecting the objection),
  reviewing it
- capa_item.py: one item of it: what it still needs, and the small saves of the «بند بند» page (one item, one
  photo, the owner and date of all items)
- capa_phone.py: answering what the phone saved with no connection and uploads later
- approvals_page.py: the «الاعتماد» page, the follow-up board per branch / manager and the month's numbers
- dept_part.py: the departments' items on the «الاعتماد» page (what waits, the list, the numbers, «لكل إدارة»)
- claims_part.py: the claims («البلاغات») on the «الاعتماد» page, a tab for each kind
- settings_page.py: «إعدادات الاعتماد»: the form, reading it and saving it
- settings_steps.py: how that page is laid out: the steps, their one-line summaries and «اختيارات أكتر»

Everything is imported here, so urls.py keeps writing `approval.decide`."""
from .decide import approval_context, _visit, decide
from .stages import stages
from .capa_page import capa, _save_actions, _review, _ops_review, _counter
from .capa_item import (
    _norm, save_dispute, apply_fields, add_photos, touch, missing_of, need_labels, state_of, shared_values,
    rejected_unchanged, capa_item_save, capa_photo_add, capa_shared, capa_late_photo,
)
from .approvals_page import _approves, approvals, BOARD_PERIODS, _sees_board, _capa_board, _month_stats
from . import claims_part, dept_part
from .settings_page import (
    ROUTING_FIELDS, MAX_STEPS, PolicyForm, _jobs, _audiences, _routing, approval_settings,
)
