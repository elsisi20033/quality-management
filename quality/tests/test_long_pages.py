"""Long pages stay short to use: the permission groups of a job open one at a time, and the system log comes in
pages of 30 lines."""
import re

from django.urls import reverse

from .. import audit
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class LongPageTests(LoggedIn):
    def test_the_permission_groups_start_closed_and_say_how_many(self):
        page = self.client.get(reverse("job_new")).content.decode()
        groups = re.findall(r'<details class="cm-sec"([^>]*)>', page)
        self.assertGreater(len(groups), 3)
        self.assertFalse([g for g in groups if "open" in g])
        self.assertIn("متعلّم", page)
        self.assertIn("form-actions", page)
        self.assertIn("data-warn-unsaved", page)

    def test_the_log_shows_thirty_lines_a_page(self):
        self.assertEqual(audit.PER_PAGE, 30)
