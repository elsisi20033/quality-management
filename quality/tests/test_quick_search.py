"""«البحث من أي صفحة» (quality/quick_search.py): finds a branch, a report, a complaint and a page whatever way the name
is written, never something the person couldn't open, and goes away with its switch."""
import datetime

from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from .. import general
from ..models import Branch, Complaint, Evaluation, GeneralSettings
from ..quick_search import as_day, has, split
from .helpers import make_user, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class WordsTests(SimpleTestCase):
    def test_letters_written_for_each_other(self):
        for typed, name in (("الاسكندريه", "الإسكندرية"), ("مصطفي", "مصطفى"), ("لؤى", "لوي"), ("سموحه", "سموحة")):
            self.assertTrue(has([typed], name), typed)
        self.assertFalse(has(["طلخا"], "المنصورة"))

    def test_signs_are_only_signs(self):
        self.assertFalse(has([".*"], "المنصورة"))

    def test_days(self):
        today = timezone.localdate()
        self.assertEqual(split("طلخا ١/٢/٢٠٢٥"), (["طلخا"], datetime.date(2025, 2, 1)))
        self.assertLessEqual(as_day(f"{today.day}/{today.month}"), today)
        self.assertIsNone(as_day("31/2"))


class QuickSearchTests(TestCase):
    def setUp(self):
        self.addCleanup(general.forget)
        self.mine, self.other = (Branch.objects.create(name=n) for n in ("الإسكندرية", "الاسكندرية الجديدة"))
        for branch in (self.mine, self.other):
            Evaluation.objects.create(branch=branch, date=timezone.localdate(), status="closed")
            Complaint.objects.create(branch=branch, date=timezone.localdate(), customer=f"عميل {branch.name}",
                                     details="ناقص")
        self.boss = make_user("boss", "admin")
        self.manager = make_user("bm", "branch_manager")
        self.manager.profile.branches.set([self.mine])
        self.client.force_login(self.boss)

    def search(self, text):
        return self.client.get(reverse("quick_search"), {"q": text}, headers={"X-Requested-With": "fetch"})

    def test_finds_each_kind(self):
        r = self.search("اسكندريه")
        self.assertEqual(len(r.context["found"]["branches"]), 2)
        self.assertEqual(len(r.context["found"]["reports"]), 2)
        self.assertEqual(len(r.context["found"]["complaints"]), 2)
        self.assertNotContains(r, "<html")   # only the results
        self.assertContains(self.search("الموردين"), reverse("suppliers"))
        c = Complaint.objects.first()
        self.assertContains(self.search(str(c.pk)), reverse("complaint_detail", args=[c.pk]))

    def test_only_what_the_person_may_open(self):
        self.client.force_login(self.manager)
        r = self.search("اسكندريه")
        self.assertContains(r, self.mine.name)
        self.assertNotContains(r, self.other.name)
        self.assertNotContains(self.search("المستخدمين"), reverse("users"))

    def test_a_page_without_the_script_and_nothing_found(self):
        r = self.client.get(reverse("quick_search"), {"q": "حاجة مش موجودة"})
        self.assertContains(r, "<html")
        self.assertContains(r, "مفيش نتيجة")

    def test_the_settings_change_it(self):
        s = GeneralSettings.get()
        s.search_rows = 1
        s.save()
        self.assertEqual(len(self.search("اسكندريه").context["found"]["branches"]), 1)
        self.assertContains(self.client.get(reverse("list")), "data-search")
        s.easy_search = False
        s.save()
        self.assertNotContains(self.client.get(reverse("list")), "data-search")
        self.assertEqual(self.search("اسكندريه").status_code, 404)
