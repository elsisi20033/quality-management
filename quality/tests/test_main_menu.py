"""The main menu's order: the company's, each person's own, and «المزيد» on a phone (main_menu.py)."""
import re

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .. import general
from ..main_menu import default_order, on_phone
from ..models import GeneralSettings, Profile
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


def set_menu(**fields):
    s = GeneralSettings.get()
    for name, value in fields.items():
        setattr(s, name, value)
    s.save()


class MenuPage(TestCase):
    """Reads the menu off a page."""

    def setUp(self):
        self.addCleanup(general.forget)   # the next test starts from the database, not this test's row

    def nav(self, page="help"):
        html = self.client.get(reverse(page)).content.decode()
        return html.split('<nav class="nav">')[1].split("</nav>")[0]

    def keys(self, html=None):
        """The links as they come, (first ones, the ones in «المزيد»)."""
        first, rest = (html or self.nav()).split('<span class="nav-rest')
        return re.findall(r'data-key="(\w+)"', first), re.findall(r'data-key="(\w+)"', rest)


class CompanyOrderTests(LoggedIn, MenuPage):
    def test_starting_order_with_four_on_a_phone(self):
        first, rest = self.keys()
        self.assertEqual(first, ["entry", "dashboard", "list", "approvals"])
        self.assertEqual(rest, ["claims", "bakery", "stockouts", "stoppages", "suppliers", "legal", "settings"])   # «الشكاوى» is for complaint staff only

    def test_changing_the_order_changes_the_menu(self):
        set_menu(menu_order=["suppliers", "settings", "gone"])
        self.assertEqual(self.keys()[0], ["suppliers", "settings", "entry", "dashboard"])

    def test_how_many_show_on_a_phone(self):
        set_menu(menu_phone=3)
        self.assertEqual(len(self.keys()[0]), 3)
        set_menu(menu_phone=0)   # all of them
        first, rest = self.keys()
        self.assertEqual((len(first), rest), (11, []))
        self.assertRegex(self.nav(), r'id="navMore"[^>]* hidden')

    def test_one_link_alone_is_not_put_in_more(self):
        self.assertEqual([on_phone(n) for n in (2, 4, 5, 6, 8)], [2, 4, 5, 4, 4])

    def test_the_open_page_lights_up_even_inside_more(self):
        nav = self.nav("suppliers")
        self.assertRegex(nav, r'class="on" data-key="suppliers"')
        self.assertIn('class="nav-more on"', nav)
        # a page opened from «الإعدادات» lights that link up
        self.assertRegex(self.nav("general_settings"), r'class="on" data-key="settings"')
        self.assertIn('class="nav-more"', self.nav("dashboard"))

    def test_saving_from_the_settings_page(self):
        url = reverse("general_settings") + "?s=menu"
        self.assertContains(self.client.get(url), 'name="menu_order" value="claims"')
        r = self.client.post(url, {"menu_order": ["claims", "list"], "menu_phone": "5"})
        self.assertEqual(r.status_code, 302)
        s = GeneralSettings.get()
        self.assertEqual((s.menu_order[:2], s.menu_phone, s.menu_own), (["claims", "list"], 5, False))
        self.assertEqual(sorted(s.menu_order), sorted(default_order()))   # the ones left out are kept, at the end


class OwnOrderTests(MenuPage):
    def setUp(self):
        super().setUp()
        self.mona = self.person("mona")
        self.client.force_login(self.mona)

    def person(self, name):
        user = User.objects.create_user(name, password="x")
        Profile.objects.create(user=user, role="quality_manager")
        return user

    def save(self, *keys):
        return self.client.post(reverse("menu_order"), {"menu_order": keys})

    def order(self):
        first, rest = self.keys()
        return first + rest

    def test_own_order_is_for_this_person_only(self):
        before = self.order()
        self.save(*reversed(before))
        self.assertEqual(self.order(), before[::-1])
        self.client.force_login(self.person("ali"))
        self.assertEqual(self.order(), before)

    def test_back_to_the_company_order(self):
        before = self.order()
        self.save(*reversed(before))
        self.assertContains(self.client.get(reverse("menu_order")), 'name="reset"')
        self.client.post(reverse("menu_order"), {"reset": "1"})
        self.assertEqual(self.order(), before)
        self.assertNotContains(self.client.get(reverse("menu_order")), 'name="reset"')

    def test_only_their_own_links_can_be_ordered(self):
        self.mona.profile.caps = ["report.quality.view", "supplier.view"]
        self.mona.profile.save()
        page = self.client.get(reverse("menu_order"))
        self.assertContains(page, 'name="menu_order" value="suppliers"')
        self.assertNotContains(page, 'name="menu_order" value="settings"')
        self.save("settings", "suppliers")   # not theirs: refused, nothing saved
        self.assertEqual(Profile.objects.get(user=self.mona).menu_order, [])

    def test_a_link_they_get_later_still_shows(self):
        self.mona.profile.menu_order = ["list", "dashboard"]
        self.mona.profile.save()
        order = self.order()
        self.assertEqual(order[:2], ["list", "dashboard"])
        self.assertGreater(len(order), 2)

    def test_the_switch_puts_everyone_on_the_company_order(self):
        before = self.order()
        self.save(*reversed(before))
        self.assertContains(self.client.get(reverse("help")), f'href="{reverse("menu_order")}"')
        set_menu(menu_own=False)
        self.assertEqual(self.order(), before)
        self.assertNotContains(self.client.get(reverse("help")), f'href="{reverse("menu_order")}"')
        self.assertRedirects(self.client.get(reverse("menu_order")), reverse("home"), fetch_redirect_response=False)
