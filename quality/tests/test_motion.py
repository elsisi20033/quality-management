"""«حركة الواجهة» (motion.css, motion.js, live-filter.js): on every page while its setting is on, on none while it is
off, and the filters that change the result without loading the page. How it looks is checked in a browser."""
from django.urls import reverse

from .. import general
from ..models import Branch, GeneralSettings
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

FILTER_PAGES = ("dashboard", "analysis", "list", "complaints", "complaint_dashboard", "suppliers", "users",
                "syslog", "monthly_summaries")


class MotionTests(LoggedIn):
    def setUp(self):
        self.addCleanup(general.forget)
        Branch.objects.create(name="البحر")

    def turn_off(self):
        s = GeneralSettings.get()
        s.motion = False
        s.save()

    def test_every_page_has_it(self):
        for name in ("dashboard", "list", "entry", "claims", "approvals", "settings", "notifications"):
            r = self.client.get(reverse(name))
            for file in ("motion.css", "motion.js", "live-filter.js"):
                self.assertContains(r, file, msg_prefix=name)
        self.client.logout()
        self.assertContains(self.client.get(reverse("login")), "motion.css")

    def test_the_setting_turns_it_off_everywhere(self):
        self.turn_off()
        for name in ("dashboard", "list", "entry"):
            r = self.client.get(reverse(name))
            for file in ("motion.css", "motion.js", "live-filter.js"):
                self.assertNotContains(r, file, msg_prefix=name)
        self.client.logout()
        self.assertNotContains(self.client.get(reverse("login")), "motion.css")

    def test_the_switch_is_on_the_settings_page(self):
        url = reverse("general_settings") + "?s=motion"
        self.assertContains(self.client.get(url), 'name="motion"')
        self.client.post(url, {})   # the box unticked
        self.assertFalse(GeneralSettings.get().motion)

    def test_the_filters_are_marked(self):
        for name in FILTER_PAGES:
            self.assertContains(self.client.get(reverse(name)), 'method="get" data-live', msg_prefix=name)
