"""«أوردرات العيش»: the bakery sends bread to the branches several times a day. Some orders have a fixed schedule (each
branch's quantities, by the days of the week), the others are only what the branches ask for. A branch reviews and changes its
quantities until the order's deadline; then the order is closed and the bakery is told how much to make.

Permissions: «bread_order.view / edit» the orders of a person's branches; «bread_make.view» the bakery: every branch's
quantities and the alert; «bakery_settings.edit» the times, deadlines, breads and the fixed schedule. One file per part:

- times.py: when an order is delivered and closed, and writing a time as people say it («6 صباحا»)
- common.py: the settings and which branches a person sees
- slots.py: the orders between two moments, or of a day
- sheet.py: the quantities of these orders, by branch and bread, with their totals
- order_page.py: the branch's page: reviewing, changing and asking
- make_page.py: the bakery's page: what to make, and the earlier days
- make_pdf.py: the PDF of a closed order, for the bakery
- closing.py: closing an order at its deadline (every minute, quality/clock.py)
- remind.py: reminding a branch that didn't do its order, shortly before the deadline (every minute too)
- alert_list.py: the alerts sent and who may get them (quality/alerts/)
- telling.py: finding those people and sending
- setup_page.py: the settings page: the times, the breads and the numbers
- schedule_page.py: the fixed schedule, by the days of the week

Everything is imported here, so urls.py writes `bakery.order_page`."""
from .times import time_words, slot_times
from .closing import close_due
from .remind import remind_due
from .order_page import order_page, order_save
from .make_page import make_page
from .make_pdf import bakery_pdf
from .setup_page import bakery_settings
from .schedule_page import bakery_schedule
