"""«المحذوفات» for everything that isn't a report (reports have their own trash: Evaluation.deleted_at).

- registry.py: which data is kept when deleted (KEPT) and which isn't, with the reason (NOT_KEPT)
- capture.py: keeping a copy of what is deleted, just before it goes (and `for_good()` to delete without one)
- restore.py: bringing it back, deleting it for good, and which records each person may see

The pages (the trash, its buttons) are in quality/views/trash_pages.py and trash_records.py."""
from .registry import KEPT, NOT_KEPT, label_of
from .capture import connect, describe, for_good
from .restore import CLASH, purge, restore, visible
