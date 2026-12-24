"""«الأخطاء»: every fault of the app is kept with its details and the system admins are told about a new one.

- recorder.py: keeps each fault that the logging handler (config/error_log.py) passes on, and deletes the old ones
- alert_list.py: the alert «خطأ جديد» (who gets it and its text can be changed in the settings)
- page.py: the page «الأخطاء» and its button «اتصلّح»"""
from .page import error_fixed, errors_page
from .recorder import tidy
