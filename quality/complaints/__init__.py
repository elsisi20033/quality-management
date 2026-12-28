"""Customer complaints (شكاوى العملاء): the call centre records a complaint about a branch, the department it goes to
hears of it, customer care («قسم الفيدباك والمتابعة») calls the customer back (feedback), and a type
that asks for it (سلامة الغذاء) waits for the branch's corrective action. Saving one builds the WhatsApp message the
call centre used to copy from the sheet, and notifies the department's people.

Every list on the screen (order channels, problem types and their causes, responsibles, departments, actions,
replies, compensation types, final statuses, feedback results) is kept in «الإعدادات › إعدادات الشكاوى»; branches
come from «الفروع والبنود» (active sales branches). A complaint keeps the names it was saved with.

Permissions: «complaint.view / edit / delete / approve (told of the branch's corrective action) / capa (writing it)», by branch;
«complaint_data.view / edit / delete» for the settings. One file per part:

- common.py: cleaning what was typed (phone, money, dates), which complaints a person sees, and the lists
- phone.py: the customer's number: who sees it («complaint_phone.view»), stars for everyone else, searching by it
- message.py: the WhatsApp message
- telling.py: finding the people of a complaint (its department's jobs, the branch, the food-safety pool)
- receiving.py: which of the company's departments receive complaints, and who in each hears of them
- alerts.py: every alert a complaint sends and who gets it (on / off, who and its text: the «التنبيهات» tab,
  quality/alerts/)
- tabs.py: the «💬 الشكاوى» tab beside the report tabs (dashboard, reports list, new report)
- list_page.py: the complaints list, its filters and the Excel export (the tab of «التقييمات والتقارير»)
- dashboard_page.py: the complaints dashboard (the tab of «اللوحة»): every chart about complaints is there
- counts.py: counting complaints by type, cause, responsible … for the dashboard's charts and the API
- filters.py: the rest of the list's filters: the problem, the compensation, what is repeated, who is responsible
- drivers.py: «الطيارين»: the complaints of each driver, however the name was spelled
- by_time.py: «تحليل الوقت والتاريخ» on the dashboard: each branch by part of the day, weekday and date
- hours.py: the hours' names, the parts of the day, and the list's filters by hour and weekday
- time_setup.py: saving «إعدادات الشكاوى › تحليل الوقت»
- driver_charge.py: charging the delivery employee: the names to pick from, and checking what was typed
- agent_charge.py: charging a call-centre employee: the names and codes, and checking what was typed
- form_page.py: recording (the tab of «تقييم جديد») and editing a complaint, and looking up a customer by phone
- followup.py: after sending: the food-safety pool, the follow-up call's alert, the complaint's log
- charging.py: «تحميل التعويض»: who pays the compensation (a department, a branch, a delivery or call-centre employee,
  customer satisfaction)
- responsibility.py: «المسؤولية والسبب الجذري»: the departments the problem is on, their corrective actions, the root
  cause
- replies.py: writing in «المتابعات»: a department (e.g. الدليفري), the call centre after it, and so on
- updates.py: reading «المتابعات» in order, with the corrective actions and the calls to the customer
- answering.py: who answers for such a department, and which complaints open for them
- detail_page.py: one complaint: feedback, corrective action, delete (no review step for now)
- photos.py: deleting a photo uploaded by mistake (the 🗑 on the complaint's page)
- videos.py: checking an uploaded video (kind, size, that it is a video) and deleting one
- setup_page.py: «إعدادات الشكاوى»
- visits.py: the branch's complaints next to its quality visits, and the items they are about

Everything is imported here, so urls.py keeps writing `complaints.complaint_list`."""
from .common import (
    _DIGITS, PHONE_RE, clean_phone, _money, _date, _time, scoped, form_branches, options, flagged,
    tree,
)
from .phone import CAP as PHONE_CAP, HIDDEN as HIDDEN_PHONE, sees_phone, shown as shown_phone, repeat_customers
from .message import LINE, _t12, whatsapp, _plain, past_count
from .telling import (
    OPS, OPS_LABEL, BRANCH, BRANCH_LABEL, branch_people, safety_pool, _ops_people, _people, job_choices, tell,
    departments,
    _notify_one,
)
from .receiving import receiving as receiving_departments
from .alerts import (
    WHO, WHO_LABELS, ALERTS, PARTS, CAPS, setting, people, recipients, text_of, send, new_alerts, notify_new,
    told_names,
)
from .answering import answerers, asked_of, may_answer
from .followup import log, may_safety, take_safety, save_safety
from .charging import save_charge
from .responsibility import save as save_responsibility, write_action, actions_for
from .replies import save as save_reply, writes_as
from .updates import timeline
from .tabs import PAGES, PAGE_CAPS, report_tabs, tabs_context, complaints_instead
from .list_page import STAGES, _stage_q, _filtered, complaint_list, _export
from .counts import _count_rows, _count_names
from .drivers import driver_rows, of_driver, one_spelling
from .hours import hour_name, bands, band_index, list_filter
from .by_time import analysis as time_analysis
from .dashboard_page import complaint_dashboard
from .form_page import FIELDS, _initial, complaint_form, lookup
from .detail_page import complaint_detail, complaint_delete
from .photos import complaint_photo_delete
from .visits import recent as recent_complaints, linked_items, visit_complaints
from .videos import KINDS as VIDEO_KINDS, InvalidVideo, check as check_video, complaint_video_delete
from .setup_page import (
    TABS, SIMPLE, KIND_LABELS, _next_order, _used, OPTION_FIELD, settings_page, _name, _active,
    _order, _settings_post, _goto_type, _delete,
)
