"""«الحسابات الغايبة»: people who haven't opened the app for some days, and the work stopped at them. Their manager is
told, and sees them at the top of «فريقي». The numbers are in «الإعدادات › الحسابات الغايبة» (AbsentSettings).
One file per part:

- work.py: the open work and who has to do each piece of it
- measure.py: who is absent now, and the work stopped at each one
- watch.py: when the accounts are checked, and keeping the list (AbsentPerson)
- alert_list.py: the alerts sent and who may get them (quality/alerts/)
- telling.py: sending them
- page.py: the list a manager sees in «فريقي»
- setup_page.py: the settings page

Everything is imported here, so the rest of the app writes `absent.check_soon`."""
from .measure import Found, find
from .watch import check, check_soon
from .telling import tell
from .page import visible
from .setup_page import absent_settings
