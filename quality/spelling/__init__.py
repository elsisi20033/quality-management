"""«تصحيح الكتابة»: when a person stops typing in a field, an AI service corrects the spelling and the page shows the
changes under the field. Nothing changes until the person accepts, and saving never depends on a service.
One file per part:

- places.py: the fields it works in, and whether it is on for one of them
- hiding.py: taking the names and long numbers out of the text before it leaves the app
- services.py: asking Gemini or Groq; when one is late, or its free limit ran out, the other is asked
- asking.py: what a service is asked, and reading its answer
- changes.py: comparing the answer with what was typed, word by word, and refusing a change that isn't spelling
- secret.py: keeping the services' keys encrypted
- check_page.py: the address the page's script calls (spelling-fix.js)
- setup_page.py: «الإعدادات › تصحيح الكتابة»

Its settings are SpellingSettings. A field gets it with `{% spelling "place" "field id" "field name" %}`
(templatetags/spelling_tags.py) and a line in places.py."""
from .check_page import spelling_check
from .places import active, first_typed, keep_typed
from .setup_page import spelling_settings, spelling_try
