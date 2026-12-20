"""The app's pages (views), one file per group of pages:

- pages.py: the home page, the dashboard, privacy and help
- entry_form.py: what the «new report» page needs to show the form
- entry_page.py: the «new report» page itself (show it and save it)
- entry_save.py: saving a report's ratings, notes and photos, and keeping the history of changes
- report_pages.py: the list of reports, one report, and changing its date / night visit
- trash_pages.py: deleting reports, the trash, restoring and deleting for good
- trash_records.py: the trash's buttons for everything else deleted (restore / delete for good)
- notification_pages.py: the notifications page (and the kinds that reach the phone)
- setup_page.py: «الفروع والبنود» (branches, items and report types)
- setup_items.py: reading items pasted / imported, and saving the items table
- export.py: the PDF and Excel reports
- photo_delete.py: deleting a report's photo uploaded by mistake (the 🗑 on the report's page)

Everything is imported here, so urls.py keeps writing `views.entry`."""
from .pages import privacy, home, dashboard_view, help_page
from .entry_form import (
    _parse_date, _grouped, _DIGITS, parse_reading, reading_rating, _entry_context, today_plan,
    _legends, _need_photo, _lock_state, _locked_text, AR_MONTHS, _month_label, _month_cards, _week_cards,
    _existing, _photos_by_item,
)
from .entry_save import (
    _LockedMeanwhile, _save_entry, _posted_target, _night_clash_text, _entry_saved, _snapshot, _diff,
    _record_change,
)
from .entry_page import _entry_report, entry
from .report_pages import (
    SORTS, STATUS_FILTERS, evaluation_list, critical_line, evaluation_detail, _can_edit, evaluation_night,
    evaluation_change_date,
)
from .trash_pages import (
    _eval_label, _what, _user_label, _log_status, _trash_keepers, evaluation_delete, _trashed, trash,
    evaluation_restore, evaluation_purge,
)
from .trash_records import deleted_restore, deleted_purge
from .notification_pages import (
    notifications, notification_kinds, _notif_done, notification_open, notification_action, notifications_bulk,
)
from .setup_items import _parse_place, _norm, _to_score, parse_item_lines, import_items, _save_matrix
from .setup_page import _branch_action, _setup_need, setup
from .photo_delete import line_photo_delete
from .export import (
    PARAMS, may_export, report_input, _report_input, _report_title, describe, make_xlsx, make_pdf, xlsx_response,
    pdf_response, report_xlsx, report_pdf,
)
