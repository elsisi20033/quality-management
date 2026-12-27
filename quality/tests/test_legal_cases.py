"""«المحاضر» of the legal affairs (quality/legal/): recording one with its rulings, who sees it, the list, the settings,
the API and «المحذوفات»."""
import datetime
import importlib

from django.apps import apps
from django.urls import reverse
from django.utils import timezone

from ..api_more import data_legal_case, data_legal_cases
from ..legal.rulings import amount
from ..main_menu import LINKS
from ..models import Branch, DeletedRecord, LegalCase, LegalEnding, LegalPenalty, Role
from ..permissions import forget_roles
from .helpers import LoggedIn, make_user, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

weekly = importlib.import_module("quality.migrations.0131_legal_affairs").start
start = importlib.import_module("quality.migrations.0133_legal_cases_start").start


class LegalCaseTests(LoggedIn):
    def setUp(self):
        self.addCleanup(forget_roles)
        self.branch = Branch.objects.create(name="طلخا")
        self.other = Branch.objects.create(name="السويس", type="warehouse")
        weekly(apps, None)
        start(apps, None)
        self.officer = make_user("lawyer", "legal")
        self.client.force_login(self.officer)

    def key(self, name):
        return LegalPenalty.objects.get(name=name).pk

    def data(self, **more):
        return {"made_on": "2026-12-01", "branch": self.branch.pk, "kind": "مخالفة", "authority": "الصحة", **more}

    def save(self, pk=None, **more):
        url = reverse("legal_edit", args=[pk]) if pk else reverse("legal_new")
        return self.client.post(url, self.data(**more))

    def fined(self, **more):
        """A saved record with a fine of 5000 in the first degree."""
        self.save(first_penalty=[self.key("الغرامة")], **{f"first_value_{self.key('الغرامة')}": "5000"}, **more)
        return LegalCase.objects.first()

    def test_the_form_starts_on_today_with_every_branch(self):
        page = self.client.get(reverse("legal_new"))
        self.assertContains(page, f'name="made_on" value="{timezone.localdate().isoformat()}"')
        for text in ("طلخا", "السويس", "البراءة", "إيقاف العقوبة", "الغلق", "النشر في جريدة رسمية"):
            self.assertContains(page, text)

    def test_the_rulings_are_saved_as_chosen(self):
        fine, close, seize = map(self.key, ("الغرامة", "الغلق", "المصادرة"))
        r = self.save(partial_no="12/2026", appeal_no="7", hearing_on="2027-01-15", first_text="حكم",
                      first_penalty=[fine, close], **{f"first_value_{fine}": "٥٬٠٠٠", f"first_open_{close}": "1"},
                      second_penalty=[seize], **{f"second_value_{seize}": "2.50", f"second_unit_{seize}": "كيلو",
                                                 f"second_value_{fine}": "9"})   # not ticked: not saved
        case = LegalCase.objects.get()
        self.assertRedirects(r, reverse("legal_detail", args=[case.pk]))
        self.assertEqual(case.first_penalties, [
            {"name": "الغرامة", "value": "5000", "unit": "جنيه", "open": False},
            {"name": "الغلق", "value": "", "unit": "", "open": True}])
        self.assertEqual(case.second_penalties, [{"name": "المصادرة", "value": "2.5", "unit": "كيلو", "open": False}])
        self.assertEqual((case.stage, case.result, case.tone, case.hearing_on),
                         ("second", "المصادرة", "bad", datetime.date(2027, 1, 15)))
        self.assertContains(self.client.get(reverse("legal_detail", args=[case.pk])), "مدة مفتوحة مش محددة")

    def test_an_ending_leaves_no_penalties(self):
        case = self.fined()
        self.save(case.pk, seen=case.updated_at.isoformat(), first_ending="البراءة", first_penalty=[self.key("الغرامة")],
                  **{f"first_value_{self.key('الغرامة')}": "5000"})
        case.refresh_from_db()
        self.assertEqual((case.first_ending, case.first_penalties, case.tone), ("البراءة", [], "good"))

    def test_what_is_missing_is_said_and_nothing_is_saved(self):
        tomorrow = (timezone.localdate() + datetime.timedelta(days=1)).isoformat()
        r = self.client.post(reverse("legal_new"), {"made_on": tomorrow, "first_penalty": [self.key("الحبس")]})
        self.assertEqual([e["field"] for e in r.context["errors"]],
                         ["made_on", "branch", "kind", "authority", f"first_value_{self.key('الحبس')}"])
        r = self.save(hearing_on="2026-11-01")
        self.assertEqual([e["field"] for e in r.context["errors"]], ["hearing_on"])
        self.assertFalse(LegalCase.objects.exists())

    def test_amounts(self):
        want = {"5000": "5000", "5,000": "5000", "1,5": "1.5", "٣٫٢٥": "3.25", "0": "", "-3": "", "x": "", "NaN": "", None: ""}
        self.assertEqual({text: amount(text) for text in want}, want)

    def test_two_people_editing_at_once(self):
        case = self.fined()
        r = self.save(case.pk, seen="an older one", kind="تانية")
        self.assertContains(r, "حد عدّل المحضر ده")
        case.refresh_from_db()
        self.assertEqual(case.kind, "مخالفة")

    def test_the_part_is_called_legal_affairs(self):
        self.assertContains(self.client.get(reverse("legal")), "<h1>الشئون القانونية</h1>")
        self.assertIn(("legal", "الشئون القانونية"), LINKS)

    def test_the_list_searches_and_filters(self):
        self.fined(partial_no="1204")
        self.save(branch=self.other.pk, kind="بيئة")
        count = lambda **q: self.client.get(reverse("legal"), q).context["count"]
        self.assertEqual([count(), count(q="1204"), count(q="بيئة"), count(branch=self.other.pk), count(stage="first"),
                          count(stage="waiting"), count(q="مفيش")], [2, 1, 1, 1, 1, 1, 0])

    def test_who_sees_what(self):
        case = self.fined()
        page = reverse("legal_detail", args=[case.pk])
        self.assertContains(self.client.get(reverse("help")), 'data-key="legal"')
        manager = make_user("manager", "branch_manager")
        self.client.force_login(manager)
        self.assertEqual(self.client.get(page).status_code, 403)
        self.assertNotContains(self.client.get(reverse("help")), 'data-key="legal"')
        # with the permission: the records of their own branches only
        manager.profile.caps = ["legal.view"]
        manager.profile.save()
        manager.profile.branches.set([self.other])
        self.assertEqual(self.client.get(page).status_code, 404)
        manager.profile.branches.set([self.branch])
        self.assertEqual(self.client.get(page).status_code, 200)
        self.assertEqual(self.client.get(reverse("legal_edit", args=[case.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("legal_delete", args=[case.pk])).status_code, 403)
        self.assertIn("legal.view", Role.objects.get(code="viewer").caps)

    def test_a_deleted_one_can_come_back(self):
        case = self.fined()
        self.client.post(reverse("legal_delete", args=[case.pk]))
        self.assertFalse(LegalCase.objects.exists())
        self.client.force_login(self.admin_user)
        self.client.post(reverse("deleted_restore", args=[DeletedRecord.objects.first().pk]))
        self.assertEqual(LegalCase.objects.get().first_penalties, case.first_penalties)

    def test_a_branch_with_records_is_not_deleted(self):
        self.fined()
        self.client.force_login(self.admin_user)
        r = self.client.post(reverse("setup"), {"kind": "branch_delete", "id": self.branch.pk}, follow=True)
        self.assertContains(r, "عليه شكاوى أو محاضر")
        self.assertTrue(Branch.objects.filter(pk=self.branch.pk).exists())

    def test_the_settings_change_the_form_and_keep_old_records(self):
        case = self.fined()
        self.assertEqual(self.client.get(reverse("legal_settings")).status_code, 403)
        self.client.force_login(self.admin_user)
        fine = LegalPenalty.objects.get(name="الغرامة")
        penalties = LegalPenalty.objects.count()
        rows = {"p-TOTAL_FORMS": penalties + 1, "p-INITIAL_FORMS": penalties, "e-TOTAL_FORMS": 1, "e-INITIAL_FORMS": 0,
                "e-0-name": "الحفظ", "e-0-order": 5, "e-0-active": "on"}
        for n, p in enumerate(LegalPenalty.objects.all()):
            rows.update({f"p-{n}-id": p.pk, f"p-{n}-name": p.name, f"p-{n}-units": p.units, f"p-{n}-order": p.order})
            if p != fine:
                rows[f"p-{n}-active"] = "on"
        rows.update({f"p-{penalties}-name": "إزالة", f"p-{penalties}-units": "متر, يوم", f"p-{penalties}-order": 9,
                     f"p-{penalties}-active": "on"})
        self.assertRedirects(self.client.post(reverse("legal_settings"), rows), reverse("legal_settings"))
        self.assertEqual(LegalPenalty.objects.get(name="إزالة").unit_list, ["متر", "يوم"])
        self.assertTrue(LegalEnding.objects.filter(name="الحفظ").exists())
        new, old = (self.client.get(url).context["degrees"][0] for url in (
            reverse("legal_new"), reverse("legal_edit", args=[case.pk])))
        self.assertNotIn("الغرامة", [p["name"] for p in new["penalties"]])
        self.assertIn("الحفظ", new["endings"])
        self.assertEqual([(p["name"], p["value"]) for p in old["penalties"] if p["on"]], [("الغرامة", "5000")])

    def test_the_api_gives_the_same(self):
        case = self.fined()
        found = data_legal_cases(Branch.objects.all(), stage="first", user=self.officer)
        self.assertEqual((found["count"], found["results"][0]["rulings"][0]["penalties"][0]["value"]), (1, "5000"))
        self.assertEqual(data_legal_case(Branch.objects.all(), case.pk, user=self.officer)["kind"], "مخالفة")
        self.assertEqual(data_legal_cases(Branch.objects.none(), user=self.officer)["count"], 0)
