"""The alerts of the app (the notifications under the bell and on the phone) and their settings.

Every alert can be switched off and given another text, and where it goes to a group of people, sent to other
people, from the settings of its own part (e.g. «إعدادات الاعتماد», «إعدادات الشكاوى») and from
«الإعدادات › التنبيهات», which shows them all. What isn't changed is sent as written in the part's list.

Each part keeps the list of its alerts next to its code (registry.PART_MODULES says where), and sends them with
`alerts.text("part.code", field=value …)`: the text to send, or "" when the alert is switched off.

The files:

- registry.py: the parts that send alerts, the Alert class, finding an alert by its key
- store.py: an alert's settings (on, who, text) and filling in its text
- people.py: the people of a job («role:<code>»), for alerts that may go to any job
- page.py: the settings: the cards shown inside each part's page, the page with all of them, saving
- reports_list.py, plan_list.py, periodic_list.py, security_list.py, exports_list.py: the alerts of the parts that aren't packages
  (reports, the visit plan, the weekly and monthly reports, security, the background PDF / Excel); the approval cycle's are in
  workflow/alert_list.py, the complaints' in complaints/alerts.py and the early warnings' in early/alert_list.py, the claims' in claims/alert_list.py, the bread orders' in bakery/alert_list.py, the products that ran out in stockouts/alert_list.py,
  the stoppages' in stoppages/alert_list.py,
  the app's faults' in errors/alert_list.py, the explainer videos' in guides/alert_list.py

Everything is imported here, so the rest of the app writes `from . import alerts` and `alerts.text(...)`."""
from .registry import PART_MODULES, Alert, parts, part, alert, may
from .store import setting, is_on, who, text, fill, save, reset
from .people import job_people, job_choices
from .page import part_context, alert_settings, alert_save
