"""The filters that start folded on a phone (dashboard, complaints, users) and say what they hold.

That they are really closed on a phone and open on a wide screen is checked in a browser: test_mobile_layout.py.
"""
from django.urls import reverse

from .helpers import LoggedIn
from .helpers import setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class PhoneFilterTests(LoggedIn):
    def test_each_filter_is_a_fold_that_is_open_without_javascript(self):
        for name in ("dashboard", "complaints", "users"):
            self.assertContains(self.client.get(reverse(name)), "data-phone-fold open>", count=1)

    def test_the_dashboard_fold_says_what_is_chosen(self):
        self.assertContains(self.client.get(reverse("dashboard")), "كل الأنواع · كل الفروع</summary>")

    def test_the_folds_say_when_a_filter_is_on(self):
        self.assertNotContains(self.client.get(reverse("complaints")), "فيه فلتر شغال")
        self.assertContains(self.client.get(reverse("complaints") + "?q=010"), "فيه فلتر شغال")
        self.assertNotContains(self.client.get(reverse("users")), "· شغال")
        self.assertContains(self.client.get(reverse("users") + "?status=off"), "· شغال")

    def test_the_dashboard_links_are_there_for_phone_and_wide_screens(self):
        page = self.client.get(reverse("dashboard"))
        self.assertContains(page, 'class="head-acts desk-acts"')
        self.assertContains(page, 'class="head-acts phone-acts"')
