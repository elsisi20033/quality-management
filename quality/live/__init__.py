"""The app keeps itself up to date, without the person pressing refresh. One file per part:

- numbers.py: a page left open: once a minute it asks what changed (presence.heartbeat), and gets the bell's number and
  what is now in the lists it shows. `static/quality/live.js` shows it: the new rows wait behind a button.
- ahead.py: the page that opens next: the phone asks for a few pages before the tap (`static/quality/ahead.js`, and
  `sw-ahead.js` keeps them for a minute).

Their switches are in «الإعدادات › تسهيل الاستخدام»."""
from .ahead import is_ahead
from .numbers import MOST_NOTIFICATIONS, answer, todo_bar
