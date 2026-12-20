"""What the users page says each person is doing: every page has its text (presence_labels.py)."""
import datetime

from django.urls import reverse

from ..models import Branch, Complaint, Profile
from ..presence import SKIP
from ..presence_labels import ACTIONS, PAGES
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

# pages whose text is made in presence.describe (it names the branch)
BUILT = {"entry", "detail"}


def named_pages():
    """Every named URL of the app that the activity is kept for (not the ones in presence.SKIP)."""
    from .. import urls
    return {p.name: "/" + str(p.pattern) for p in urls.urlpatterns
            if p.name and not ("/" + str(p.pattern)).startswith(SKIP)}


class PresenceLabelTests(LoggedIn):
    def test_every_page_has_an_activity_text(self):
        """A new page must be added to PAGES (or ACTIONS) in presence_labels.py, or the users page shows only
        «بيستخدم البرنامج» for whoever has it open."""
        missing = sorted(name for name in named_pages() if name not in PAGES and name not in ACTIONS
                         and name not in BUILT)
        self.assertEqual(missing, [], "add these pages to PAGES or ACTIONS in quality/presence_labels.py")

    def test_no_page_is_in_both_lists_and_no_old_names(self):
        self.assertEqual(set(PAGES) & ACTIONS, set())
        from .. import urls
        known = {p.name for p in urls.urlpatterns if p.name}
        self.assertEqual(sorted((set(PAGES) | ACTIONS) - known), [])

    def heard(self, page):
        Profile.objects.update_or_create(user=self.admin_user, defaults={"role": "admin", "activity": "", "last_seen": None})
        self.client.post(reverse("presence"), {"page": page})
        return Profile.objects.get(user=self.admin_user).activity

    def test_complaint_and_supplier_pages_have_their_own_text(self):
        self.assertEqual(self.heard(reverse("complaints")), "بيتصفح الشكاوى")
        self.assertEqual(self.heard(reverse("complaint_new")), "بيسجّل شكوى")
        self.assertEqual(self.heard(reverse("complaint_dashboard")), "على لوحة الشكاوى")
        self.assertEqual(self.heard(reverse("suppliers")), "بيتصفح تقييمات الموردين")
        self.assertEqual(self.heard(reverse("general_settings")), "في الإعدادات العامة")

    def test_complaint_names_its_branch_only_for_who_may_open_it(self):
        branch = Branch.objects.create(name="النخيل", type="sales")
        c = Complaint.objects.create(date=datetime.date(2026, 12, 1), branch=branch, phone="01000000000",
                                     type="نقص عدد", details="ناقص")
        self.assertEqual(self.heard(reverse("complaint_detail", args=[c.pk])), "بيشوف شكوى «النخيل»")
        stranger = self.client
        from django.contrib.auth.models import User
        other = User.objects.create_user("x", password="x")
        Profile.objects.create(user=other, role="inspector")
        stranger.force_login(other)
        stranger.post(reverse("presence"), {"page": reverse("complaint_detail", args=[c.pk])})
        self.assertEqual(Profile.objects.get(user=other).activity, "بيشوف شكوى")

    def test_a_button_keeps_the_page_text(self):
        """A background call (the complaint form's customer lookup) doesn't wipe out «بيسجّل شكوى»."""
        self.heard(reverse("complaint_new"))
        self.client.get(reverse("complaint_lookup") + "?phone=01000000000")
        self.assertEqual(Profile.objects.get(user=self.admin_user).activity, "بيسجّل شكوى")
