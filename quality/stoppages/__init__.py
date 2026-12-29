"""«توقف العمل»: when a branch or the call centre stopped working, for how long and why. Somebody writes that a place
stopped, and «رجع يشتغل» ends it; a stoppage that is already over can be written with both its times. It is only
information: nothing else in the app depends on it.

Permissions: «stoppage.view / edit / delete» the branches' stoppages, by branch; «stoppage_centre.view / edit / delete» the
call centre's; «stoppage_bar.view» the bar on top of every page; «stoppage_settings.edit» the reasons and the settings. One file per part:

- common.py: which stoppages and places a person sees or may change
- bar.py: the bar on top of the pages, and the address an open page asks for it again
- form.py: the form of one stoppage, and what is wrong in it
- report.py: the buttons and the edit page: it stopped, it works again, changing, deleting
- page.py: the page: writing one, what is stopped now, and the log with the totals
- alert_list.py: the alerts sent and who may get them (quality/alerts/)
- telling.py: finding those people and sending
- setup_page.py: the settings page: the reasons and the numbers

Writing a time, a length of time and adding up times come from quality/stockouts/ (common.py, summary.py).

Everything is imported here, so urls.py writes `stoppages.stoppages_page`."""
from .common import may_open, open_now, visible
from .bar import stoppage_bar
from .page import stoppages_page
from .report import stoppage_add, stoppage_back, stoppage_delete, stoppage_edit
from .setup_page import stoppage_settings
