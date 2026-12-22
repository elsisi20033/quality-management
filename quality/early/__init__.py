"""«الإنذار المبكر»: tells the people of a branch when its rating drops or its complaints rise, before the problem
grows. Every number is in «الإعدادات › الإنذار المبكر» (EarlySettings). One file per part:

- measure.py: the rules: which branches dropped and which have more complaints than usual, now
- watch.py: when the branches are checked, opening a warning, ending it when the problem is gone
- alert_list.py: the alerts sent and who may get them (quality/alerts/)
- telling.py: finding the people of a warning and sending it
- page.py: the page with the warnings, and the card on the dashboard
- setup_page.py: the settings page

Everything is imported here, so the rest of the app writes `early.early_warnings`."""
from .measure import Found, find
from .watch import check, check_soon
from .telling import may_see, people, tell
from .page import dashboard_card, early_warnings, visible
from .setup_page import early_settings
