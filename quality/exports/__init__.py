"""PDF and Excel reports made in the background: the person asks, keeps working, and gets a notification (the bell
and the phone) as soon as the file is ready; the file waits in «تقاريري» for a few days.

The files:

- registry.py: the kinds of background report («sources»: the reports list's PDF / Excel …) and `register` to add one
- runner.py: `start` (ask for a report), the worker threads that make them one by one, the notification, and `tidy`
  (once a minute: stuck requests, old files)
- pages.py: asking from a page, «تقاريري», a request's status, opening the file

Its settings are in «الإعدادات العامة» (in the background or not, how many at once, kept how many days, stuck after)
and its alerts («التقرير جاهز»، «التقرير محصلش») in exports_list.py of quality/alerts/.

Everything is imported here, so the rest of the app writes `from . import exports` and `exports.start(...)`."""
from .registry import Source, SOURCES, register, source
from .runner import start, kick, work_now, run, tell, tidy
from .pages import export_start, exports, export_status, export_file
