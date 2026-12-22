"""The menu under the person's name, and who gets «الشكاوى» in the main menu."""
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from ..models import Branch, Profile, Role
from .helpers import setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

COMPLAINTS = ["complaint.view", "report.maintenance.view"]


class MenuCase(TestCase):
    def setUp(self):
        self.branch = Branch.objects.create(name="البستان")

    def sign_in(self, role="branch_manager", caps=(), branches=(), home="", name="u"):
        user = User.objects.create_user(name, password="x", first_name="منى")
        profile = Profile.objects.create(user=user, role=role, caps=list(caps), home=home)
        profile.branches.set(branches)
        self.client.force_login(user)
        return user

    def page(self, name="help"):
        return self.client.get(reverse(name))

    def menu(self):
        return self.page().content.decode().split('class="me-menu"')[1].split("</details>")[0]

    def nav(self, name="help"):
        return self.page(name).content.decode().split('<nav class="nav">')[1].split("</nav>")[0]


class AccountMenuTests(MenuCase):
    def test_shows_name_job_and_the_only_branch(self):
        self.sign_in(branches=[self.branch])
        menu = self.menu()
        self.assertIn("منى", menu)
        self.assertIn("البستان", menu)

    def test_several_branches_are_not_named(self):
        self.sign_in(branches=[self.branch, Branch.objects.create(name="الشروق")])
        self.assertNotIn("البستان", self.menu())

    def test_only_allowed_pages_and_no_empty_group(self):
        self.sign_in(caps=["analysis.view"])
        menu = self.menu()
        self.assertIn(reverse("analysis"), menu)
        self.assertNotIn(reverse("builder"), menu)
        self.assertIn("التحليل والتقارير", menu)
        self.assertNotIn("<h2>المتابعة</h2>", menu)

    def test_a_few_pages_are_one_group(self):
        self.sign_in(caps=["analysis.view", "early.view"])
        menu = self.menu()
        self.assertIn("<h2>المتابعة والتقارير</h2>", menu)
        self.assertNotIn("<h2>التحليل والتقارير</h2>", menu)

    def test_account_settings_are_always_there(self):
        self.sign_in()
        menu = self.menu()
        for name in ("password_change", "help", "logout"):
            self.assertIn(reverse(name), menu)
        self.assertIn('id="themeTgl"', menu)

    def test_every_icon_is_drawn(self):
        """A page whose icon isn't in _icons.html would show an empty tile."""
        self.client.force_login(User.objects.create_superuser("root", "", "x"))
        html = self.page().content.decode()
        used = {part.split('"')[0] for part in html.split('<use href="#')[1:]}
        self.assertGreater(len(used), 10)
        self.assertEqual([u for u in used if f'<symbol id="{u}"' not in html], [])


class ComplaintsLinkTests(MenuCase):
    def test_link_for_people_who_open_on_complaints(self):
        self.sign_in(caps=COMPLAINTS, home="complaints", branches=[self.branch])
        nav = self.nav("complaints")
        self.assertIn(f'href="{reverse("complaints")}" class="on"', nav)
        self.assertIn(f'href="{reverse("list")}" class=""', nav)    # one lit link, not two

    def test_the_jobs_opening_page_decides(self):
        """Changing «يفتح على» of the job in the settings adds or removes the link."""
        self.sign_in(role="cs", caps=COMPLAINTS)
        job = Role.objects.create(code="cs", name="خدمة العملاء")
        self.assertNotIn(reverse("complaints"), self.nav())
        job.home = "complaints"
        job.save()
        self.assertIn(reverse("complaints"), self.nav())

    def test_no_link_for_others(self):
        self.sign_in(caps=COMPLAINTS, branches=[self.branch])
        nav = self.nav("complaints")
        self.assertNotIn(reverse("complaints"), nav)
        self.assertIn(f'href="{reverse("list")}" class="on"', nav)

    def test_link_for_people_who_see_no_reports(self):
        self.sign_in(caps=["complaint.view"])
        self.assertIn(reverse("complaints"), self.nav())
