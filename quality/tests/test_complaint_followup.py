"""Customer complaints after they are sent: the customer's name and the Hotline default on the form, who is
notified by who is responsible, the food-safety pool of the quality supervisors, «الشكوى اتأكدت؟» and who pays the
compensation (only the call-centre manager and supervisors), the complaint's log and the dashboard's split."""
from django.contrib.auth.models import User
from django.urls import reverse

from ..models import Branch, Complaint, ComplaintEvent, ComplaintType, Notification, Profile
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class ComplaintFollowupTests(LoggedIn):
    def setUp(self):
        self.bahr = Branch.objects.create(name="البحر")
        self.shorouk = Branch.objects.create(name="الشروق")
        self.bm = self.user("bm", "branch_manager", [self.bahr])
        self.bm2 = self.user("bm2", "branch_manager", [self.shorouk])

    def user(self, name, role, branches=()):
        u = User.objects.create_user(name, password="x", first_name=name)
        Profile.objects.create(user=u, role=role).branches.set(branches)
        return u

    def new(self, **extra):
        """Record a complaint as the system admin; returns it."""
        self.client.force_login(self.admin_user)
        d = {"phone": "01000000055", "customer": "عميل تجريبي", "branch": self.bahr.pk, "channel": "Hotline",
             "type": "نقص عدد", "cause": "خطأ موظف فرع", "responsible": "الفرع - تعبئة", "details": "ناقص بطاطس",
             "action": "إرسال النواقص", "reply": "تم إرضاؤه بالتعويض", "compensated": "1",
             "comp_type": "منتج بديل/مجاني", "comp_cost": "150"}
        d.update(extra)
        self.client.post(reverse("complaint_new"), d)
        return Complaint.objects.latest("id")

    def told(self, user):
        return Notification.objects.filter(user=user).exists()

    def test_form_starts_on_hotline_and_the_message_has_the_name(self):
        r = self.client.get(reverse("complaint_new"))
        self.assertContains(r, 'value="Hotline" checked')
        c = self.new()
        r = self.client.get(reverse("complaint_detail", args=[c.pk]))
        self.assertContains(r, "*اسم العميل:* عميل تجريبي")

    def test_who_is_told_by_who_is_responsible(self):
        dm = self.user("dm", "delivery_manager")
        cs = self.user("cs", "cs_supervisor")
        self.new()   # on the branch: its own manager, not the other branch's nor delivery
        self.assertEqual((self.told(self.bm), self.told(self.bm2), self.told(dm)), (True, False, False))
        Notification.objects.all().delete()
        self.new(responsible="الطيار", driver="مندوب")   # on the driver: إدارة التوصيل
        self.assertEqual((self.told(dm), self.told(self.bm)), (True, False))
        Notification.objects.all().delete()
        self.new(responsible="الكول سنتر", cause="خطأ في تسجيل الطلب")   # on the call centre
        self.assertEqual((self.told(cs), self.told(dm)), (True, False))

    def test_food_safety_pool(self):
        q1, q2 = self.user("q1", "inspector", [self.shorouk]), self.user("q2", "inspector", [self.shorouk])
        c = self.new(type="سلامة غذاء", cause="جسم غريب", responsible="الكول سنتر")
        self.assertEqual((c.safety, c.capa_required, c.stage[0]), (True, False, "safety"))
        # the branch and every quality supervisor hear of it, whatever their branches
        self.assertTrue(all(self.told(u) for u in (self.bm, q1, q2)))
        url = reverse("complaint_detail", args=[c.pk])
        self.client.force_login(q1)
        self.assertContains(self.client.get(url), "أنا هاخدها")
        self.client.post(url, {"step": "take"})
        c.refresh_from_db()
        self.assertEqual(c.safety_by, q1)
        # the second one sees who has it and can't take it or decide
        self.client.force_login(q2)
        self.assertContains(self.client.get(url), "q1")
        self.client.post(url, {"step": "take"})
        self.client.post(url, {"step": "safety", "safety_action": "زيارة الفرع", "safety_open": "1"})
        c.refresh_from_db()
        self.assertEqual((c.safety_by, c.safety_open), (q1, None))
        # not there any more: no corrective action, on to the feedback call
        self.client.force_login(q1)
        self.client.post(url, {"step": "safety", "safety_action": "مراجعة الكاميرات", "safety_open": "0",
                               "safety_note": "اتأكدت"})
        c.refresh_from_db()
        self.assertEqual((c.safety_open, c.capa_required, c.stage[0]), (False, False, "feedback"))
        self.assertTrue(ComplaintEvent.objects.filter(complaint=c, text__contains="مش قائمة").exists())
        # the stage filter of the list matches
        self.client.force_login(self.admin_user)
        self.assertEqual(self.client.get(reverse("complaints") + "?stage=safety").context["total"], 0)

    def test_charge_to_a_branch_only_by_the_call_centre(self):
        c = self.new()
        url = reverse("complaint_detail", args=[c.pk])
        self.assertEqual(c.charge_label, "مركز تكلفة إدارة التشغيل")
        ops = self.user("qm", "quality_manager")   # sees complaints, but doesn't charge them
        self.client.force_login(ops)
        self.assertEqual(self.client.post(url, {"step": "charge", "charge_to": "care"}).status_code, 403)
        sup = self.user("cs", "cs_supervisor")
        self.client.force_login(sup)
        page = self.client.get(url)
        # the branch and who asked are lists: the branches, and the managers of the complaint's branch
        self.assertContains(page, '<select class="input" id="ce" name="charge_branch">')
        self.assertContains(page, '<optgroup label="مديرين الفرع"><option >bm</option>')
        self.assertNotContains(page, "<option >bm2</option>")   # the other branch's manager
        branch_form = {"step": "charge", "charge_to": "branch", "charge_branch": "الشروق"}
        self.client.post(url, branch_form)
        c.refresh_from_db()
        self.assertEqual(c.charge_to, "dept")   # the reason and who asked are needed
        self.client.post(url, {**branch_form, "charge_reason": "تكرار الغلطة", "charge_asked_by": "اسم مكتوب بإيدي"})
        c.refresh_from_db()
        self.assertEqual(c.charge_to, "dept")   # only a name from the list
        self.client.post(url, {**branch_form, "charge_branch": "فرع مش موجود", "charge_reason": "تكرار الغلطة",
                               "charge_asked_by": "bm"})
        c.refresh_from_db()
        self.assertEqual(c.charge_to, "dept")   # only one of the branches
        self.client.post(url, {**branch_form, "charge_reason": "تكرار الغلطة", "charge_asked_by": "bm"})
        c.refresh_from_db()
        self.assertEqual(c.charge_label, "الفرع: الشروق")
        self.assertEqual(c.charge_asked_by, "bm")
        self.assertTrue(ComplaintEvent.objects.filter(complaint=c, text__contains="الفرع: الشروق").exists())
        self.assertTrue(Notification.objects.filter(user=self.bm, text__contains="اتحمّل على").exists())
        self.client.force_login(self.admin_user)
        r = self.client.get(reverse("complaint_dashboard") + "?preset=month")
        self.assertIn("تحميل على الفروع", [x["name"] for x in r.context["by_charge"]])

    def test_asked_by_lists_the_branch_operations_and_sector_managers(self):
        from ..models import Role
        from ..permissions import forget_roles
        sector = Role.objects.create(code="sector", name="مدير القطاع", caps=["view_all"],
                                     parent=Role.objects.get(code="admin"))
        ops = Role.objects.create(code="ops", name="مدير التشغيل", caps=["view_all"], parent=sector)
        bm_role = Role.objects.get(code="branch_manager")
        bm_role.parent = ops
        bm_role.save()
        forget_roles()
        self.user("ops1", "ops")
        self.user("sec1", "sector")
        c = self.new()
        self.client.force_login(self.user("cs", "cs_supervisor"))
        page = self.client.get(reverse("complaint_detail", args=[c.pk]))
        self.assertEqual(page.context["charge_askers"], [("مديرين الفرع", ["bm"]), ("مديرين التشغيل", ["ops1"]),
                                                         ("مديرين القطاع", ["sec1"])])

    def test_who_recorded_and_edited_only_for_the_call_centre_and_delivery(self):
        c = self.new()
        c.feedback, c.feedback_by = "تم حل الشكوى بشكل مرضي", self.admin_user
        c.save()
        url = reverse("complaint_detail", args=[c.pk])
        for job, sees in (("cs_supervisor", True), ("cs_manager", True), ("delivery_supervisor", True),
                          ("delivery_manager", True), ("quality_manager", False)):
            self.client.force_login(self.user("u_" + job, job))
            page = self.client.get(url)
            self.assertEqual(page.context["may"]["who"], sees, job)
            self.assertEqual("مين عمل ومين عدّل" in page.content.decode(), sees, job)
            # the names are in no other place of the page either
            self.assertEqual(self.admin_user.username in page.content.decode(), sees, job)
            api = self.client.get(f"/api/v1/complaints/{c.pk}").status_code
            self.assertIn(api, (200, 401, 403, 404))
        # the permission is a box on the job: giving it to the quality manager shows the names
        from ..models import Role
        from ..permissions import forget_roles
        role = Role.objects.get(code="quality_manager")
        role.caps = [*role.caps, "complaint_who.view"]
        role.save()
        forget_roles()
        self.client.force_login(self.user("q2", "quality_manager"))
        self.assertContains(self.client.get(url), "مين عمل ومين عدّل")

    def test_who_in_the_api_and_the_excel(self):
        from ..api_more.complaints import _complaint_json
        c = self.new()
        c.feedback_by = self.admin_user
        c.save()
        self.assertIn("created_by", _complaint_json(c))
        self.assertNotIn("created_by", _complaint_json(c, who=False))
        self.assertNotIn("feedback_by", _complaint_json(c, who=False))
        # the file itself needs «تصدير», which the complaints supervisor's job starts without
        from ..models import Role
        from ..permissions import forget_roles
        role = Role.objects.get(code="cs_supervisor")
        role.caps = [*role.caps, "export.view"]
        role.save()
        forget_roles()
        for job, columns in (("cs_supervisor", True), ("quality_manager", False)):
            self.client.force_login(self.user("x_" + job, job))
            r = self.client.get(reverse("complaints") + "?export=xlsx")
            from io import BytesIO

            from openpyxl import load_workbook
            head = [cell.value for cell in load_workbook(BytesIO(r.content)).active[1]]
            self.assertEqual("سجلها" in head, columns, job)

    def test_unverified_goes_to_customer_satisfaction_and_off_the_branch(self):
        c = self.new()
        self.client.force_login(self.user("cs", "cs_manager"))
        self.client.post(reverse("complaint_detail", args=[c.pk]),
                         {"step": "charge", "charge_to": "care"})
        c.refresh_from_db()
        self.assertEqual((c.charge_to, c.charge_label), ("care", "إرضاء العملاء"))
        self.assertTrue(ComplaintEvent.objects.filter(text="ترضية عميل — شكوى غير مؤكدة").exists())
        self.client.force_login(self.admin_user)
        r = self.client.get(reverse("complaint_dashboard") + "?preset=month")
        self.assertEqual((r.context["kpi"]["total"], r.context["kpi"]["unverified"], r.context["rows"]), (1, 1, []))

    def test_settings_keep_the_pool_box_and_the_supervisor_actions(self):
        t = ComplaintType.objects.get(name="نقص عدد")
        self.client.post(reverse("complaint_settings"), {"tab": "types", "what": "type", "pk": t.pk, "action": "save",
                                                         "name": t.name, "active": "1", "safety_pool": "1"})
        t.refresh_from_db()
        self.assertTrue(t.safety_pool)
        r = self.client.get(reverse("complaint_settings") + "?tab=follow")
        self.assertContains(r, "مراجعة الكاميرات")


class ComplaintEntryTests(LoggedIn):
    """The form after the user's notes: the last complaint's branch and channel, the usual responsible of a cause,
    «موثقة» from the photos, the delivery fee, the charge and «تنبيه» on the form, the page after saving, and the
    follow-up call as its own job."""

    def setUp(self):
        self.bahr = Branch.objects.create(name="البحر")
        self.shorouk = Branch.objects.create(name="الشروق")

    def user(self, name, role, branches=()):
        u = User.objects.create_user(name, password="x", first_name=name)
        Profile.objects.create(user=u, role=role).branches.set(branches)
        return u

    def data(self, **extra):
        d = {"phone": "01000000055", "customer": "عميل تجريبي", "branch": self.shorouk.pk, "channel": "Talabat",
             "type": "نقص عدد", "cause": "خطأ موظف فرع", "responsible": "الفرع - تعبئة", "details": "ناقص بطاطس",
             "action": "إرسال النواقص", "reply": "تقبل الاعتذار", "compensated": "0"}
        d.update(extra)
        return d

    def edit(self, c, **extra):
        return self.client.post(reverse("complaint_edit", args=[c.pk]), self.data(date=c.date.isoformat(), **extra))

    def test_last_branch_and_channel_and_usual_responsible(self):
        from ..complaints import tree
        self.client.post(reverse("complaint_new"), self.data())
        j = self.client.get(reverse("complaint_lookup") + "?phone=01000000055").json()
        self.assertEqual((j["branch"], j["channel"]), (self.shorouk.pk, "Talabat"))
        suggest = next(t for t in tree() if t["name"] == "نقص عدد")["suggest"]
        self.assertEqual((suggest["خطأ موظف فرع"], suggest["خطأ في تسجيل الطلب"]), ("الفرع - تعبئة", "الكول سنتر"))
        # the settings change a cause's default responsible
        from ..models import ComplaintCause, ComplaintResponsible
        x = ComplaintCause.objects.get(type__name="نقص عدد", name="خطأ موظف فرع")
        driver = ComplaintResponsible.objects.get(name="الطيار")
        self.client.post(reverse("complaint_settings"), {"tab": "types", "what": "cause", "type": x.type_id,
                                                         "pk": x.pk, "action": "save", "name": x.name, "active": "1",
                                                         "responsible": driver.pk})
        x.refresh_from_db()
        self.assertEqual(x.responsible, driver)

    def test_documented_from_photos_and_delivery_fee(self):
        from .helpers import big_photo
        self.client.post(reverse("complaint_new"), self.data(compensated="1", comp_type="توصيل مجاني"))
        self.assertFalse(Complaint.objects.exists())   # free delivery asks for the delivery fee
        self.client.post(reverse("complaint_new"), self.data(compensated="1", comp_type="توصيل مجاني",
                                                             comp_cost="25", documented="1"))
        c = Complaint.objects.get()
        self.assertEqual((c.comp_cost, c.documented), (25, False))   # no photos = not documented, whatever is sent
        self.edit(c, compensated="1", comp_type="توصيل مجاني", comp_cost="25", photos=big_photo())
        c.refresh_from_db()
        self.assertTrue(c.documented)

    def test_charge_on_the_form_and_the_page_after_saving(self):
        r = self.client.post(reverse("complaint_new"), self.data(charge="care", warning="1"))
        c = Complaint.objects.get()
        self.assertEqual((c.charge_to, c.verified, c.warning), ("care", "no", True))
        page = self.client.get(r["Location"])
        self.assertTemplateUsed(page, "quality/complaints/sent.html")
        self.assertContains(page, "شكوى جديدة")
        self.assertContains(page, "*التحميل:* إرضاء العملاء")
        self.assertContains(page, "*الشكوى تنبيه*")
        # someone who records complaints but isn't the call-centre manager / supervisor can't change it afterwards
        self.client.force_login(self.user("dm", "delivery_supervisor"))
        self.edit(c, charge="dept")
        c.refresh_from_db()
        self.assertEqual(c.charge_to, "care")
        self.client.force_login(self.user("cs", "cs_supervisor"))
        self.edit(c, charge="dept")
        c.refresh_from_db()
        self.assertEqual((c.charge_to, c.verified, c.warning), ("dept", "", False))
        self.assertTrue(ComplaintEvent.objects.filter(complaint=c, text__contains="مركز تكلفة").exists())

    def test_feedback_is_its_own_job(self):
        from ..models import Role
        role = Role.objects.get(code="cs_feedback")
        self.assertEqual((role.name, role.parent.code), ("قسم الفيدباك والمتابعة", "cs_manager"))
        fb = self.user("fb", "cs_feedback")
        self.client.post(reverse("complaint_new"), self.data())
        c = Complaint.objects.get()
        url = reverse("complaint_detail", args=[c.pk])
        # nothing else to wait for: the follow-up team hears of it straight away
        self.assertTrue(Notification.objects.filter(user=fb, text__contains="الفيد باك").exists())
        self.client.force_login(self.user("cs", "cs_supervisor"))   # records complaints, doesn't call back
        self.assertEqual(self.client.post(url, {"step": "feedback", "feedback": "العميل مش بيرد"}).status_code, 403)
        self.client.force_login(fb)
        self.client.post(url, {"step": "feedback", "feedback": "العميل مش بيرد"})
        c.refresh_from_db()
        self.assertEqual((c.feedback, c.stage[0]), ("العميل مش بيرد", "done"))
