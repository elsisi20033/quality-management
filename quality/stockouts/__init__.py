"""«لاست المنتجات»: a branch says that a product ran out and since when; the call centre sees it at once in a big bar
on top of every page, until somebody says it is available again
(or until the branch closes, or for a length of time: then it ends by itself). The time between the two is kept, to know how long
each product was out. It is only information: nothing else in the app depends on it.

Permissions: «stockout.view / edit (says it ran out, says it is back) / delete», by branch; «stockout_bar.view» the bar;
«stockout_settings.edit» the products and the settings. One file per part:

- common.py: which stockouts and branches a person sees, and writing a length of time
- bar.py: the bar on top of the pages, and the address an open page asks for it again
- report.py: the buttons: it ran out, it is available, delete
- past.py: writing down one that is over already, from when to when
- ending.py: until when it is out, and ending it when that time comes
- summary.py: how many times and how long each product and each branch was out
- page.py: the page: reporting, what is out now, and the log
- alert_list.py: the alerts sent and who may get them (quality/alerts/)
- telling.py: finding those people and sending
- products.py: the products under their groups, and changing both from the settings page
- setup_page.py: the settings page: the products, the closing times and the numbers

Everything is imported here, so urls.py writes `stockouts.stockouts_page`."""
from .common import clock, duration, form_branches, visible
from .bar import bar_rows, stockout_bar
from .report import start_time, stockout_back, stockout_delete, stockout_report
from .ending import end_due
from .summary import totals
from .page import stockouts_page
from .past import stockout_past
from .setup_page import stockout_settings
