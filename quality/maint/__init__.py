"""«توجيه وتقرير الصيانة»: every problem that waits on maintenance in one place, whether a branch reported it («البلاغات»)
or a visit found it. The maintenance manager says for each one whether it is structural work or work inside the branch,
sees how many there are of each type in every branch, and takes a PDF of one type to send to the maintenance company.
The types and the report's settings are in «الإعدادات › البلاغات» (MaintenanceType, ClaimSettings).

- found.py: finding those problems, each as one `Problem`, with its type
- filters.py: the filters of the page and of the PDF (type, branch, period)
- sort.py: saving the types picked on the page
- page.py: the page
- report.py: the PDF

Everything is imported here, so the rest of the app writes `from . import maint`."""
from .found import maintenance_claims, may_see_line, may_sort, problems, types_for
from .sort import maint_sort
from .page import maint
from .report import maint_pdf
