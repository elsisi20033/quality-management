"""What happens around the cause of a problem and after its corrective action:

1. «نوع السبب»: the branch manager picks the cause type of each item from a list (the branch itself, maintenance, a
   supplier …), edited from «إعدادات الاعتماد › أنواع الأسباب».
2. A cause type with a department sends the item to that department: it answers and closes it from «بنود الإدارات»,
   with a deadline and a «late» alert; the branch manager isn't asked for a preventive action there.
   The branch can also answer «المشكلة تبع إدارة تانية»: it picks the department and writes why, and the item goes
   there once the review accepts it (or right away, by the settings).
3. «اتنفذ فعلاً؟»: in the branch's next visit, the supervisor marks the earlier actions done or not done.
4. A branch that keeps closing visits without a corrective action is escalated.

Each part can be switched off and its numbers changed from «إعدادات الاعتماد» (ApprovalPolicy). One file per part:

- common.py: whether the cause type list is in use, the departments the branch can pick, and the department an item goes to
- reach.py: who in a department hears of an item, and which branches' items a person of it sees
- types_page.py: «أنواع الأسباب»: adding, renaming, ordering, switching off and deleting cause types
- routing.py: sending items to their department, its answer, and the alert when it's late
- inbox_page.py: the department's answer to an item (the list is on «الاعتماد»)
- verify.py: «اتنفذ فعلاً؟» on the page of the branch's next visit
- habit.py: escalating a branch that keeps closing visits without a corrective action

Everything is imported here, so the rest of the app writes `from . import causes` and `causes.route_items(...)`."""
from .common import types_on, active_types, choice_departments, goes_to
from .reach import dept_people, items_reaching
from .types_page import cause_types
from .routing import route_items, route_accepted, answer, sweep_departments, open_items
from .inbox_page import dept_items, dept_item_answer
from .verify import verify_rows, verify_context, capa_verify
from .habit import check_habit
