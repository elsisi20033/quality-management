"""Approval of reports and their corrective action («إجراء اعتماد زيارة الجودة والإجراء التصحيحي»).

  supervisor saves ──► pending ──approve (QM, or automatically when the time runs out)──► capa
        ▲                │                                                               │
        └── returned ◄───┘ reject + reason                  branch manager writes it ──► (capa_ops) ──► capa_review
                                                                                          │      │
                                        capa_returned ◄── reject + reason per item (QM) ──┘      │
                                            └── branch manager fixes it ──► capa_review          │
                                                           accept (QM, or automatically) ──► closed

Instead of the corrective action of an item, the branch manager may object to its rating («اعتراض على التقييم»,
with a reason and the rating they think is right). The disputed items go to the reviewer with the actions; the
reviewer accepts a dispute (the rating changes, logged in «سجل التعديلات») or rejects it with a reason. A rejected
dispute, or an accepted one whose new rating is still a problem, goes back to the branch manager for its corrective
action. Someone with the report's «يرفض الاعتراض» box (e.g. the operations manager) may also reject an objection
once it was sent (the item was rated right): it goes back to the branch manager the same way. A visit with open
disputes is never accepted automatically. A visit with no problems closes as soon as it
is approved. Each stage can be switched off and every deadline
changed from «إعدادات الاعتماد» (ApprovalPolicy). Operations and sector managers only follow: they are told,
and escalated to when the branch manager is late, but never approve or hold up the cycle.
Deadlines are applied by `sweep()`, run from a middleware at most once a minute and by
`manage.py sweep_deadlines`.
When switched on, operations approve the corrective action before the approver reviews it (capa_ops: approve on,
or send items back to the branch manager). Anyone may stand in for an absent person between two dates («البديل»:
they get their steps and notifications), and a manager above may do the step of the job under theirs (step_in). Each report (quality visit, maintenance report, branch visit) has its own settings and
can be switched on or off; quality visits are on by default.

The files:

- deadlines.py: the approval settings of a report and counting hours (working days or not)
- people.py: who approves, who writes the corrective action, who follows, substitutes, who may do which step
- telling.py: who is told of each event, and the notifications
- alert_list.py: every alert of the cycle (on / off and its text: «إعدادات الاعتماد» and «الإعدادات › التنبيهات»)
- capa_items.py: the corrective-action items: problems, suggestions, objections to a rating and their review
- ready_answers.py: whole answers accepted before, for «الإجراء بصورة ودوسة»
- steps.py: each step of the cycle (save, approve, reject, write the action, review, accept, close)
- ready_items.py: sending the corrective action item by item, and the after-fix photo that comes on its fix date
- repeats.py: a problem that came back after its actions: when the root cause is asked for
- unsent.py: «كتبت ومابعتش»: the reminder to whoever wrote in the action and didn't send it
- critical.py: the immediate alert when a critical item gets 0
- newer_visit.py: a newer visit of the branch closes the old visit's corrective actions on the same items
  («اتكررت في زيارة يوم …» / «اتحلت في زيارة يوم …»)
- sweep.py: deadlines (approving / accepting automatically, reminders, escalation, closing without an action)

Everything is imported here, so the rest of the app keeps writing `workflow.approve(...)`.
"""
from .deadlines import weekend, policy, active, _next_midnight, add_hours, hours_between, time_left_label
from .people import (
    user_label, _active, sees, _visit_managers, approvers, branch_managers, capa_writers, followers, principals,
    _substitutes, scope_for, _above, _approves, may_approve, may_review_capa, may_review_dept, _writes_capa, may_write_capa, capa_todo, may_dispute,
    may_counter, ops_reviewers, _ops_reviews, may_ops_review, on_behalf,
)
from .telling import (
    AUDIENCES, AUDIENCE_LABELS, route, audience_label, resolve, tell, alert, notify, _log,
    name, what, url, capa_url,
)
from .alert_list import ALERTS, PARTS
from .capa_items import (
    problem_lines, _set, summary, previous_problem, previous_action, SUGGEST_FIELDS, suggestions, recurring_lines,
    sync_actions, line_scale, dispute_choices, _dispute_detail, settle_disputes, counter_disputes, review_capa,
)
from .ready_answers import ready_answers, still_new
from .steps import (
    after_save, approve, reject_visit, submit_capa, to_review, ops_decide, reject_capa, accept_capa, close,
)
from .critical import critical_people, sees_critical, critical_alert
from .newer_visit import CAPA_STAGES, settle_with, settle_older, settle_from_newer
from .ready_items import mark_sent, split, send_ready, finish_with_ready, ask_owed_photos
from .repeats import past_actions, failed_actions
from .unsent import unsent_items, tell_unsent
from .sweep import sweep, _sweep_one, close_due, _close_missed, _remind, _escalate, _last, sweep_soon
