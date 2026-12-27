"""The filters of the complaints list (complaints/filters.py): compensation, what is repeated, who is responsible."""
import datetime

from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from ..complaints import filters
from ..models import Branch, Complaint, ComplaintTimeSettings, Department, Profile
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class ComplaintFilterTests(LoggedIn):

    def setUp(self):
        self.bahr = Branch.objects.create(name="البحر")
        self.shorouk = Branch.objects.create(name="الشروق")

    def add(self, **values):
        return Complaint.objects.create(**{
            "date": timezone.localdate(), "branch": self.bahr, "phone": "01000000055", "channel": "Hotline",
            "type": "جودة", "cause": "البرودة", "responsible": "الطيار", "details": "اتأخر", "action": "اعتذار",
            "reply": "تقبل", **values})

    def page(self, **params):
        return self.client.get(reverse("complaints"), params)

    def found(self, **params):
        return {c.pk for c in self.page(**params).context["rows"]}

    def test_by_compensation(self):
        none = self.add()
        small = self.add(compensated=True, comp_cost=40, comp_type="توصيل مجاني")
        big = self.add(compensated=True, comp_cost=200, comp_type="استرجاع نقدي", charge_to="branch", charge_branch="البحر")
        self.assertEqual(self.found(comp="1"), {small.pk, big.pk})
        self.assertEqual(self.found(comp="0"), {none.pk})
        self.assertEqual(self.found(cost_from="١٠٠"), {big.pk})   # Arabic digits
        self.assertEqual(self.found(cost_to="50"), {small.pk})    # not the ones without a compensation
        self.assertEqual(self.found(cost_from="10", cost_to="500"), {small.pk, big.pk})
        self.assertEqual(self.found(cost_from="كلام"), {none.pk, small.pk, big.pk})
        self.assertEqual(self.found(comp_type="استرجاع نقدي"), {big.pk})
        self.assertEqual(self.found(charge="branch"), {big.pk})
        self.assertEqual(self.found(charge="dept"), {small.pk})   # not the ones with nothing to charge
        self.assertEqual(self.found(charge_branch="البحر"), {big.pk})

    def test_repeated_customer_problem_and_driver(self):
        a = self.add(driver="أسامة")
        b = self.add(driver="اسامه", phone="01000000066")
        c = self.add(branch=self.shorouk)
        self.assertEqual(self.found(repeat="customer"), {a.pk, c.pk})
        self.assertEqual(self.found(repeat="problem"), {a.pk, b.pk})
        self.assertEqual(self.found(repeat="driver"), {a.pk, b.pk})
        self.assertEqual(self.found(repeat="customer", times="3"), set())
        self.assertEqual(self.found(repeat="wrong"), set())
        # before the period: not counted
        Complaint.objects.filter(pk=c.pk).update(date=timezone.localdate() - datetime.timedelta(days=70))
        self.assertEqual(self.found(repeat="customer"), set())

    def test_the_settings_say_from_how_many_times(self):
        self.add()
        self.add()
        self.assertEqual(len(self.found(repeat="customer")), 2)
        url = reverse("complaint_settings") + "?tab=time"
        self.assertContains(self.client.get(url), 'name="repeat_times"')
        data = {"tab": "time", "what": "time", "action": "save", "basis": "order", "day_start": "6",
                "band_hours": "3", "daily_up_to": "31"}
        self.client.post(url, {**data, "repeat_times": "3"})
        self.assertEqual(self.found(repeat="customer"), set())
        self.client.post(url, {**data, "repeat_times": "1"})   # once isn't repeated: refused
        self.assertEqual(ComplaintTimeSettings.get().repeat_times, 3)

    def test_by_responsible_and_cause_also_when_not_the_main_one(self):
        a = self.add(responsible="الفرع - تعبئة", cause="التأخير")
        b = self.add(extra_responsibles=["الفرع - تعبئة"], extra_causes=["التأخير"])
        self.add()
        self.assertEqual(self.found(resp="الفرع - تعبئة"), {a.pk, b.pk})
        self.assertEqual(self.found(cause="التأخير"), {a.pk, b.pk})
        self.assertEqual(self.found(cause="التأخير", resp="الطيار"), {b.pk})

    def test_by_person_and_asked_department(self):
        sami = User.objects.create_user("sami", first_name="سامي")
        dept = Department.objects.create(name="إدارة الاختبار")
        a = self.add(safety=True, safety_by=sami)
        b = self.add(charge_to="driver", charge_driver="أسامة")
        c = self.add()
        c.dept_actions.create(department=dept, written_by=sami, action="تم")
        self.assertEqual(self.found(person=f"safety:{sami.pk}"), {a.pk})
        self.assertEqual(self.found(person=f"dept:{sami.pk}"), {c.pk})
        self.assertEqual(self.found(person="paid:اسامه"), {b.pk})
        self.assertEqual(self.found(person="wrong"), set())
        self.assertEqual(self.found(asked=dept.name), {c.pk})
        self.assertContains(self.page(person=f"safety:{sami.pk}"), "مشرف الجودة اللي استلمها: سامي")

    def test_who_recorded_it_needs_its_permission(self):
        care = User.objects.create_user("care", first_name="موظفة الكول")
        c = self.add(created_by=care, feedback_by=care)
        self.assertEqual(self.found(person=f"made:{care.pk}"), {c.pk})
        self.assertContains(self.page(), "موظفة الكول")
        manager = User.objects.create_user("bm", password="x")
        Profile.objects.create(user=manager, role="branch_manager").branches.set([self.bahr])
        self.client.force_login(manager)
        self.assertEqual(self.found(), {c.pk})
        self.assertNotContains(self.page(), "موظفة الكول")
        self.assertEqual(self.found(person=f"made:{care.pk}"), set())

    def test_the_other_filters(self):
        a = self.add(root_cause="التلاجة", feedback="راضي", final_status="تحميل", verified="yes", warning=True,
                     documented=True, safety=True, channel="Talabat", action="إرسال", reply="رفض")
        b = self.add()
        for name, value in {"root": "التلاجة", "feedback": "راضي", "final": "تحميل", "verified": "yes", "warning": "1",
                            "documented": "1", "safety": "1", "channel": "Talabat", "did": "إرسال",
                            "reply": "رفض"}.items():
            self.assertEqual(self.found(**{name: value}), {a.pk}, name)
        self.assertEqual(self.found(verified="none"), {b.pk})

    def test_what_is_on_shows_and_each_can_be_taken_off(self):
        self.add(driver="كريم", compensated=True, comp_cost=50)
        page = self.page(driver="كريم", comp="1", cause="")
        chips = {x["text"]: x["url"] for x in page.context["f"]["chips"]}
        self.assertEqual(set(chips), {"الطيار / المندوب: كريم", "التعويض: اتعوّض"})
        self.assertEqual(chips["الطيار / المندوب: كريم"], "comp=1")
        self.assertTrue(page.context["f"]["more_on"])
        self.assertFalse(self.page(comp="1").context["f"]["more_on"])

    def test_no_box_hides_the_forms_own_address(self):
        # form.action is what live-filter.js asks for: a box with one of these names would take its place
        self.add()
        page = self.page()
        self.assertFalse({"action", "method", "target", "submit"} & set(filters.PARAMS))
        self.assertNotContains(page, '<select id="f-action"')

    def test_excel_has_the_same_complaints(self):
        import io

        from openpyxl import load_workbook
        self.add()
        c = self.add(compensated=True, comp_cost=90)
        r = self.page(cost_from="50", export="xlsx")
        rows = list(load_workbook(io.BytesIO(r.content)).active.values)
        self.assertEqual([row[0] for row in rows[1:]], [c.pk])
