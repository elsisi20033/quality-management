"""«الزيارة اللي قبلها»: what the branch's report before this one says, shown next to this one. One file per part:

- reports.py: which report is the one before, and finding an item in it
- changes.py: «إيه اللي اتغيّر» at the top of a report: the problems fixed, the ones still there and the new ones

Each part has its switch in «الإعدادات › تسهيل الاستخدام» (GeneralSettings, the fields that start with easy_).
Everything is imported here, so the rest of the app writes `from . import previous` and `previous.changes(...)`."""
from .reports import report_before, item_finder
from .changes import changes
