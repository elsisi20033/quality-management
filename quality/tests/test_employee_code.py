"""«كود الموظف» on a person's page: optional, never shared by two people, shown and searched on the users page."""
from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.urls import reverse

from ..api_more.org_data import data_people
from ..models import Branch, Profile
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class EmployeeCodeTests(LoggedIn):
    def setUp(self):
        self.branch = Branch.objects.create(name="البستان")

    def save(self, username, code="", user=None, name=None):
        """Send the add form (or the edit form of `user`)."""
        url = reverse("user_edit", args=[user.pk]) if user else reverse("user_new")
        return self.client.post(url, {
            "full_name": name or username, "username": username, "employee_code": code, "role": "inspector",
            "branches": [self.branch.pk], "password": "" if user else "Qual1ty-Pass!"})

    def code_of(self, username):
        return Profile.objects.get(user__username=username).employee_code

    def test_the_code_is_saved_shown_and_edited(self):
        self.save("ahmed", " A12 ")
        self.assertEqual(self.code_of("ahmed"), "A12")
        user = User.objects.get(username="ahmed")
        self.assertContains(self.client.get(reverse("user_edit", args=[user.pk])), 'value="A12"')
        self.assertContains(self.client.get(reverse("users")), "<bdi>A12</bdi>")
        self.save("ahmed", "A12", user=user)   # saving again doesn't clash with oneself
        self.save("ahmed", "", user=user)
        self.assertEqual(self.code_of("ahmed"), "")

    def test_many_people_may_have_no_code(self):
        self.save("ahmed")
        self.save("mona")
        self.assertEqual((self.code_of("ahmed"), self.code_of("mona")), ("", ""))

    def test_two_people_cannot_share_a_code(self):
        self.save("ahmed", "a12", name="أحمد علي")
        r = self.save("mona", "A12")
        self.assertContains(r, "الكود ده متسجل لـ«أحمد علي»")
        self.assertFalse(User.objects.filter(username="mona").exists())
        # the database refuses it too, for anything that doesn't go through the form
        self.save("mona")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Profile.objects.filter(user__username="mona").update(employee_code="A12")

    def test_arabic_digits_are_the_same_code_and_search_finds_it(self):
        self.save("ahmed", "٤٥٧")
        self.save("mona", "900")
        self.assertEqual(self.code_of("ahmed"), "457")
        for typed in ["457", "٤٥٧"]:
            with self.subTest(typed=typed):
                rows = self.client.get(reverse("users"), {"q": typed}).context["rows"]
                self.assertEqual([r["u"].username for r in rows], ["ahmed"])

    def test_the_api_lists_the_code(self):
        self.save("ahmed", "457")
        people = data_people(Branch.objects.all(), user=self.admin_user)["results"]
        self.assertEqual({p["username"]: p["employee_code"] for p in people}["ahmed"], "457")
