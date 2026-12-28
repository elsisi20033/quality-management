"""«تحميل التعويض» (complaints/charging.py): «إرضاء العملاء» is one choice and one line, and a delivery complaint may be
charged to the delivery employee, whose money isn't counted in the compensation paid."""
from importlib import import_module

from django.apps import apps
from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from ..builder.src_other import COMPLAINTS
from ..complaints.driver_charge import names_in
from ..models import CARE_CENTRE, Branch, Complaint, ComplaintEvent, Department, Profile
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

CARE_CHOICE = "إرضاء العملاء (أو مش قادرين نتأكد منها)"


class ChargingTests(LoggedIn):
    def setUp(self):
        self.bahr = Branch.objects.create(name="البحر")
        self.shorouk = Branch.objects.create(name="الشروق")
        # «إرضاء عميل» goes to the department «إرضاء العملاء», as in the real app
        from ..models import ComplaintResponsible
        care, _ = Department.objects.get_or_create(name=CARE_CENTRE)
        ComplaintResponsible.objects.filter(name="إرضاء عميل").update(department=care)

    def user(self, name, role, branches=()):
        u = User.objects.create_user(name, password="x", first_name=name)
        Profile.objects.create(user=u, role=role).branches.set(branches)
        return u

    def data(self, **extra):
        return {"phone": "01000000055", "customer": "عميل تجريبي", "branch": self.bahr.pk, "channel": "Hotline",
                "type": "نقص عدد", "cause": "خطأ موظف فرع", "responsible": "الفرع - تعبئة", "details": "ناقص بطاطس",
                "action": "إرسال النواقص", "reply": "تم إرضاؤه بالتعويض", "compensated": "1",
                "comp_type": "منتج بديل/مجاني", "comp_cost": "100", **extra}

    def new(self, **extra):
        self.client.force_login(self.admin_user)
        self.client.post(reverse("complaint_new"), self.data(**extra))
        return Complaint.objects.latest("id")

    def edit(self, c, **extra):
        self.client.post(reverse("complaint_edit", args=[c.pk]), self.data(date=c.date.isoformat(), **extra))
        c.refresh_from_db()

    def charge(self, c, **form):
        self.client.post(reverse("complaint_detail", args=[c.pk]), {"step": "charge", **form})
        c.refresh_from_db()

    def page(self, c):
        return self.client.get(reverse("complaint_detail", args=[c.pk]))

    def dashboard(self):
        return self.client.get(reverse("complaint_dashboard") + "?preset=month").context

    # ── «إرضاء العملاء» ──

    def test_customer_satisfaction_is_one_line_however_it_was_chosen(self):
        by_department = self.new(responsible="إرضاء عميل", charge="dept")
        self.new(charge="care")
        self.assertEqual((by_department.charge_to, by_department.verified), ("care", "no"))
        d = self.dashboard()
        self.assertEqual([(r["name"], r["n"], r["cost"]) for r in d["by_charge"]], [(CARE_CENTRE, 2, 200)])
        self.assertEqual((d["kpi"]["unverified"], d["rows"]), (2, []))

    def test_customer_satisfaction_is_one_choice(self):
        page = self.page(self.new(responsible="إرضاء عميل"))
        self.assertEqual([k for k, _ in page.context["charges"]], ["branch", "care"])
        self.assertContains(page, CARE_CHOICE)
        self.assertNotContains(page, "مركز تكلفة إرضاء العملاء")

    def test_correcting_the_responsible_leaves_customer_satisfaction(self):
        c = self.new(responsible="إرضاء عميل")
        self.client.force_login(self.user("dm", "delivery_supervisor", [self.bahr]))   # may not choose the payer
        self.edit(c, responsible="الفرع - تعبئة", charge="dept")
        self.assertEqual((c.charge_to, c.verified), ("dept", ""))

    def test_old_complaints_are_moved_and_can_be_moved_back(self):
        c = self.new()
        Complaint.objects.filter(pk=c.pk).update(department=CARE_CENTRE, charge_to="dept", verified="")
        other = self.new()
        migration = import_module("quality.migrations.0125_charge_driver")
        migration.one_customer_satisfaction(apps, None)
        c.refresh_from_db(), other.refresh_from_db()
        self.assertEqual((c.charge_to, c.verified, other.charge_to), ("care", "no", "dept"))
        self.assertTrue(ComplaintEvent.objects.filter(complaint=c, text=migration.LOG_LINE).exists())
        migration.back_to_the_department(apps, None)
        c.refresh_from_db()
        self.assertEqual((c.charge_to, c.verified), ("dept", ""))

    # ── the delivery employee ──

    def delivery(self):
        """A complaint about a driver, opened by someone who may charge it."""
        self.user("sup1", "delivery_supervisor", [self.bahr])
        self.user("sup2", "delivery_supervisor", [self.shorouk])
        c = self.new(responsible="الطيار", driver="كريم علي")
        self.client.force_login(self.user("cs", "cs_manager"))
        return c

    def test_a_delivery_complaint_offers_the_employee_instead_of_the_branch(self):
        page = self.page(self.delivery())
        self.assertEqual([k for k, _ in page.context["charges"]], ["dept", "driver", "care"])
        self.assertEqual(names_in(page.context["driver_askers"]), ["sup1"])   # the supervisor of the complaint's own branch
        self.assertEqual(page.context["charge_drivers"], ["كريم علي"])

    def test_a_branch_complaint_does_not_offer_a_delivery_employee(self):
        c = self.new()
        self.assertEqual([k for k, _ in self.page(c).context["charges"]], ["dept", "branch", "care"])
        self.charge(c, charge_to="driver", charge_driver="كريم", driver_reason="سبب", driver_asked_by="sup1")
        self.assertEqual(c.charge_to, "dept")

    def test_charging_the_employee_needs_his_name_the_reason_and_the_supervisor(self):
        c = self.delivery()
        good = {"charge_to": "driver", "charge_driver": "كريم علي", "driver_reason": "وقع الأوردر",
                "driver_asked_by": "sup1"}
        for wrong in ({"charge_driver": ""}, {"driver_reason": ""}, {"driver_asked_by": "sup2"}):
            self.charge(c, **{**good, **wrong})
            self.assertEqual(c.charge_to, "dept", wrong)
        self.charge(c, **good)
        self.assertEqual((c.charge_label, c.charge_reason, c.charge_asked_by),
                         ("موظف الدليفري: كريم علي", "وقع الأوردر", "sup1"))
        self.assertTrue(ComplaintEvent.objects.filter(complaint=c, text__contains="كريم علي").exists())
        self.assertContains(self.page(c), "موظف الدليفري: كريم علي")

    def test_what_the_employee_pays_is_not_compensation_paid(self):
        c = self.delivery()
        self.charge(c, charge_to="driver", charge_driver="كريم علي", driver_reason="سبب", driver_asked_by="sup1")
        self.new(comp_cost="30")
        d = self.dashboard()
        self.assertEqual((d["kpi"]["total"], d["kpi"]["cost"], d["rows"][0]["cost"]), (2, 30, 30))
        self.assertEqual([(r["name"], r["cost"]) for r in d["dept_cost"]], [("التشغيل", 30)])
        self.assertEqual(sum(r["cost"] for r in d["by_charge"]), 30)
        self.assertEqual((d["employees_pay"]["n"], d["employees_pay"]["cost"]), (1, 100))
        self.assertEqual(self.client.get(reverse("complaints")).context["cost"], 30)
        paid = COMPLAINTS.rows(self.admin_user).values_list("company_cost", flat=True)
        self.assertEqual(sorted(paid), [0, 30])

    def test_editing_keeps_the_employee(self):
        c = self.delivery()
        self.charge(c, charge_to="driver", charge_driver="كريم علي", driver_reason="سبب", driver_asked_by="sup1")
        self.client.force_login(self.admin_user)
        self.edit(c, responsible="الطيار", driver="كريم علي", charge="dept", details="تفاصيل تانية")
        self.assertEqual((c.charge_to, c.details), ("driver", "تفاصيل تانية"))
        self.assertEqual(c.date, timezone.localdate())

    # ── the delivery employee, on the recording form ──

    PAYS = {"responsible": "الطيار", "driver": "كريم علي", "charge": "driver", "charge_driver": "كريم علي",
            "driver_reason": "وقع الأوردر", "driver_asked_by": "sup1"}

    def test_recording_a_complaint_the_employee_pays(self):
        self.user("sup1", "delivery_supervisor", [self.bahr])
        c = self.new(**self.PAYS)
        self.assertEqual((c.charge_label, c.charge_reason, c.charge_asked_by),
                         ("موظف الدليفري: كريم علي", "وقع الأوردر", "sup1"))
        self.assertTrue(ComplaintEvent.objects.filter(complaint=c, text__contains="كريم علي").exists())
        self.assertEqual(self.dashboard()["kpi"]["cost"], 0)

    def test_recording_needs_his_name_the_reason_the_supervisor_and_a_delivery_complaint(self):
        self.user("sup1", "delivery_supervisor", [self.bahr])
        self.user("sup2", "delivery_supervisor", [self.shorouk])
        self.client.force_login(self.admin_user)
        for field, value in (("charge_driver", ""), ("driver_reason", ""), ("driver_asked_by", "sup2")):
            r = self.client.post(reverse("complaint_new"), self.data(**{**self.PAYS, field: value}))
            self.assertEqual([e["field"] for e in r.context["errors"]], [field])
        r = self.client.post(reverse("complaint_new"), self.data(**{**self.PAYS, "responsible": "الفرع - تعبئة"}))
        self.assertEqual([e["field"] for e in r.context["errors"]], ["charge"])
        self.assertFalse(Complaint.objects.exists())

    def test_with_no_compensation_there_is_nothing_for_him_to_pay(self):
        c = self.new(**self.PAYS, compensated="0", reply="تقبل الاعتذار")
        self.assertEqual((c.charge_to, c.charge_driver), ("dept", ""))

    def test_the_recording_form_has_the_names_of_each_branch(self):
        self.user("sup1", "delivery_supervisor", [self.bahr])
        self.user("sup2", "delivery_supervisor", [self.shorouk])
        self.new(responsible="الطيار", driver="كريم علي")
        names = self.client.get(reverse("complaint_new")).context["delivery"]
        self.assertEqual(names[self.bahr.pk], {"askers": [("مشرف خدمة توصيل", ["sup1"])], "drivers": ["كريم علي"]})
        self.assertEqual(names[self.shorouk.pk], {"askers": [("مشرف خدمة توصيل", ["sup2"])], "drivers": []})

    def test_the_delivery_managers_may_have_asked_too(self):
        """The branch's supervisors first, then the managers who have no branch of their own."""
        self.user("area", "delivery_manager")
        c = self.delivery()
        self.assertEqual(names_in(self.page(c).context["driver_askers"]), ["sup1", "area"])
        self.charge(c, charge_to="driver", charge_driver="كريم علي", driver_reason="سبب", driver_asked_by="area")
        self.assertEqual((c.charge_to, c.charge_asked_by), ("driver", "area"))

    # ── the call-centre employee ──

    AGENT = {"responsible": "الكول سنتر", "charge": "agent", "charge_agent": "منى سعيد", "agent_code": "٤٥٠",
             "agent_reason": "سجّل الأوردر غلط", "agent_asked_by": "lead"}

    def call_centre(self):
        """The call centre's manager, and an employee with a code on the account."""
        self.user("lead", "cs_manager")
        agent = self.user("سامي", "cs_supervisor")
        Profile.objects.filter(user=agent).update(employee_code="77")

    def test_a_call_centre_complaint_offers_its_employee_instead_of_the_branch(self):
        self.call_centre()
        c = self.new(responsible="الكول سنتر")
        page = self.page(c)
        self.assertEqual([k for k, _ in page.context["charges"]], ["dept", "agent", "care"])
        self.assertIn({"name": "سامي", "code": "77"}, page.context["charge_agents"])
        self.assertEqual(sorted(names_in(page.context["agent_askers"])), ["lead", "سامي"])

    def test_charging_the_call_centre_employee_with_the_code(self):
        self.call_centre()
        c = self.new(responsible="الكول سنتر")
        good = {"charge_to": "agent", "charge_agent": "منى سعيد", "agent_code": "٤٥٠", "agent_reason": "غلط في التسجيل",
                "agent_asked_by": "lead"}
        for wrong in ({"charge_agent": ""}, {"agent_reason": ""}, {"agent_asked_by": "حد تاني"}):
            self.charge(c, **{**good, **wrong})
            self.assertEqual(c.charge_to, "dept", wrong)
        self.charge(c, **good)
        self.assertEqual((c.charge_to, c.charge_agent, c.charge_agent_code), ("agent", "منى سعيد", "450"))
        self.assertIn("منى سعيد", c.charge_label)
        self.assertIn("450", c.charge_label)
        self.assertIn({"name": "منى سعيد", "code": "450"}, self.page(c).context["charge_agents"])   # known next time
        d = self.dashboard()
        self.assertEqual((d["kpi"]["cost"], d["employees_pay"]["cost"]), (0, 100))
        self.charge(c, charge_to="dept")   # back to the department: nothing of the employee stays
        self.assertEqual((c.charge_agent, c.charge_agent_code), ("", ""))

    def test_the_code_finds_the_name_and_the_name_its_code(self):
        self.call_centre()
        for typed in ({"charge_agent": "", "agent_code": "77"}, {"charge_agent": "سامي", "agent_code": ""}):
            c = self.new(**{**self.AGENT, **typed})
            self.assertEqual((c.charge_to, c.charge_agent, c.charge_agent_code), ("agent", "سامي", "77"))

    def test_recording_a_complaint_the_call_centre_employee_pays(self):
        self.call_centre()
        c = self.new(**self.AGENT)
        self.assertEqual((c.charge_agent, c.charge_agent_code, c.charge_reason, c.charge_asked_by),
                         ("منى سعيد", "450", "سجّل الأوردر غلط", "lead"))
        r = self.client.post(reverse("complaint_new"), self.data(**{**self.AGENT, "responsible": "الفرع - تعبئة"}))
        self.assertEqual([e["field"] for e in r.context["errors"]], ["charge"])
        self.edit(c, responsible="الكول سنتر", charge="dept", details="تفاصيل تانية")   # editing keeps the employee
        self.assertEqual((c.charge_to, c.details), ("agent", "تفاصيل تانية"))

    def test_the_setting_decides_who_may_be_charged(self):
        from ..models import ComplaintResponsible
        self.call_centre()
        c = self.new(responsible="الكول سنتر")
        r = ComplaintResponsible.objects.get(name="الكول سنتر")
        self.client.post(reverse("complaint_settings"), {"tab": "resp", "what": "resp", "action": "save", "pk": r.pk,
                                                         "name": r.name, "department": r.department_id, "active": "1"})
        self.assertEqual([k for k, _ in self.page(c).context["charges"]], ["dept", "branch", "care"])
