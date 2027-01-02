"""The link with the HR system (the other app): its employees show by name inside the «الشهادات الصحية» item of the legal
affairs' report, each marked «موجودة / مش موجودة». One file per part:

- client.py: asking the HR system (read only, with an API key made there)
- sync.py: copying its branches and employees here every few minutes, so the report opens fast and works when it is down
- states.py: who is on leave and who stopped coming (absent some days in a row)
- ranks.py: the order of the jobs (managers, their assistants, chefs …) and the groups they show under
- form_list.py: the names on the «new report» page, and reading what was marked
- saved.py: keeping the marks with the report, and showing them with where each person is now
- setup_page.py: «الإعدادات › الشهادات الصحية وربط الـHR»

Its data is in models/hr.py (HrSettings, HrBranch, HrEmployee, HealthCheck)."""
from .form_list import Marks, form_list, read_marks
from .saved import board, marks_of, save_marks
from .setup_page import hr_settings, hr_sync_now
from .sync import sync_soon
