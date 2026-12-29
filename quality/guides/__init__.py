"""«فيديوهات الشرح»: the explainer videos inside the app. Each person sees their own job's video first, then the subjects
meant for their job; a card on the page they start from reminds them, and some pages have «شرح الصفحة دي». The videos
are added and changed from «الإعدادات › فيديوهات الشرح». One file per part:

- places.py: the pages that can have the button «شرح الصفحة دي»
- mp4.py: reading a video's length from its file
- files.py: checking an uploaded video and putting it in its place
- common.py: the videos one person sees, and how far they got
- page.py: the page «فيديوهات الشرح», and noting what was watched
- setup_page.py: the settings page, adding, changing and deleting a video
- watched.py: who watched their job's video, and reminding the others
- alert_list.py: the reminder's text (quality/alerts/)

What templates use is in templatetags/guide_tags.py. Many videos at once: `manage.py load_guides`.
Everything is imported here, so urls.py writes `guides.guides_page`."""
from .files import InvalidGuide, put_file
from .common import mine, may_watch
from .page import guides_page, guide_seen, guide_hide
from .setup_page import guide_settings, guide_edit, guide_delete
from .watched import guide_watched, guide_remind
