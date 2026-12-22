"""«الإعدادات»: the page that gathers every settings page of the app, in a few groups.

The page shows only the groups; a group shows its pages; a page shows the few settings people change often, with the
rest under «اختيارات أكتر». Each person sees only what their permissions open.

The files:

- groups.py: the groups and their pages (name, address, permission): the one list to add a new settings page to
- search.py: what the search box finds: every page, and the settings inside the general and the approval pages
- attention.py: the yellow strips («لسه فاضية»): something switched on that is still missing its data
- page.py: the page itself, and the «← الإعدادات» line on top of every settings page

Everything is imported here, so the rest of the app imports from the package (`from . import hub`)."""
from .groups import visible_groups, visible_tools
from .search import entries
from .attention import warnings
from .page import settings_hub, back_link
