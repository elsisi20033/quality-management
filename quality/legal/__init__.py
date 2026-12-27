"""«المحاضر» of the legal affairs: every report (محضر) written against a branch, its case numbers, its hearing, and what
each court degree ruled. The weekly checklist of the branches' licences is an ordinary report type, not here.

- common.py: which records a person may see, and locking one before changing it
- rulings.py: a ruling on the form: its fields, and reading the penalties that were sent
- form_page.py: recording and editing one
- list_page.py: the list, its search and filters
- detail_page.py: one record, and deleting it
- settings_page.py: the penalties, their units, and the endings with no penalty

Everything is imported here, so the rest of the app writes `from . import legal`."""
from .common import scoped
from .form_page import legal_form
from .list_page import filtered, legal_list
from .detail_page import legal_delete, legal_detail
from .settings_page import legal_settings
