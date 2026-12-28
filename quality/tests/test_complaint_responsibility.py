"""«المسؤولية والسبب الجذري» on a complaint: who sets it, the departments told and their corrective action, who may
open the complaint for that, the root cause, and the call centre's note on food safety."""
from django.contrib.auth.models import User
from django.urls import reverse

from ..complaints import _stage_q
from ..models import (AlertSetting, Branch, Complaint, ComplaintDeptAction, ComplaintOption, ComplaintResponsible,
                      ComplaintType, DeletedRecord, Department, Notification, Profile, Role)
from ..permissions import forget_roles
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class ResponsibilityTests(LoggedIn):
    def setUp(self):
        self.bahr = Branch.objects.create(name="البحر")
        self.shorouk = Branch.objects.create(name="الشروق")
        self.factory = Branch.objects.create(name="المصنع", type="factory")
        # the warehouse's job has no complaint permission at all
        self.stores = Department.objects.create(name="المخازن", takes_complaints=True, complaint_roles=["keeper"])
        self.empty = Department.objects.create(name="المشتريات", takes_complaints=True, complaint_roles=["buyer"])
        for code in ("keeper", "buyer", "other"):
            Role.objects.create(code=code, name=code, caps=[])
        forget_roles()
        self.keeper = self.user("keeper1", "keeper", [self.factory])
        self.sup = self.user("sup", "cs_supervisor")
        self.sup2 = self.user("sup2", "cs_supervisor")
        ComplaintType.objects.filter(name="جودة").update(asks_dept_action=True)   # off: test_complaint_dept_action.py
        for name in ("خامة تالفة", "تخزين غلط"):
            ComplaintOption.objects.create(kind="root", name=name)
        Notification.objects.all().delete()

    def user(self, name, role, branches=()):
        u = User.objects.create_user(name, password="x", first_name=name)
        Profile.objects.create(user=u, role=role).branches.set(branches)
        return u

    def form(self, **extra):
        return {"phone": "01000000055", "customer": "عميل تجريبي", "branch": self.bahr.pk, "channel": "Hotline",
                "type": "جودة", "cause": "جودة", "responsible": "الفرع - تجهيز", "details": "طعم متغير",
                "action": "إرسال النواقص", "reply": "تقبل الاعتذار", "compensated": "0", **extra}

    def new(self, **extra):
        self.client.force_login(self.sup)
        self.client.post(reverse("complaint_new"), self.form(**extra))
        return Complaint.objects.latest("id")

    def url(self, c):
        return reverse("complaint_detail", args=[c.pk])

    def ask(self, c, *depts, by=None, **extra):
        self.client.force_login(by or self.sup)
        return self.client.post(self.url(c), {"step": "cause", "ask_dept": [d.pk for d in depts], **extra}, follow=True)

    def notes(self, user):
        return list(Notification.objects.filter(user=user).values_list("text", flat=True))

    def test_supervisor_puts_it_on_the_warehouse_which_writes_its_action(self):
        c = self.new()
        self.assertEqual(self.notes(self.keeper), [])
        self.ask(c, self.stores, ask_note="راجعوا التبريد", root_cause="تخزين غلط", root_note="التلاجة واقفة")
        c.refresh_from_db()
        self.assertEqual((c.root_cause, c.root_note, c.root_by), ("تخزين غلط", "التلاجة واقفة", self.sup))
        self.assertIn("المسؤولية على المخازن", self.notes(self.keeper)[0])
        # the warehouse keeper has no complaint permission, but opens this one and writes its action
        self.client.force_login(self.keeper)
        page = self.client.get(self.url(c))
        self.assertContains(page, "راجعوا التبريد")
        self.assertContains(page, 'name="dept_text"')
        self.assertNotContains(page, "01000000055")
        self.assertNotContains(page, 'name="ask_dept"')
        action = c.dept_actions.get()
        data = {"step": "dept_action", "dept_action": action.pk, "dept_cause": "التلاجة", "dept_text": ""}
        self.client.post(self.url(c), data)
        action.refresh_from_db()
        self.assertEqual(action.action, "")   # both are needed
        self.client.post(self.url(c), {**data, "dept_text": "اتصلحت"})
        action.refresh_from_db()
        self.assertEqual((action.action, action.written_by), ("اتصلحت", self.keeper))
        self.assertTrue(any("المخازن كتبت" in t for t in self.notes(self.sup2)))
        # written: unticking doesn't throw it away
        self.ask(c)
        self.assertEqual(c.dept_actions.count(), 1)

    def test_only_the_call_centre_managers_set_it_and_only_the_department_answers(self):
        c = self.new()
        feedback = self.user("fb", "cs_feedback")
        self.client.force_login(feedback)
        self.assertNotContains(self.client.get(self.url(c)), 'name="ask_dept"')
        self.assertEqual(self.ask(c, self.stores, by=feedback).status_code, 403)
        self.assertEqual(self.ask(c, self.stores, by=self.user("m", "cs_manager")).status_code, 200)
        action = c.dept_actions.get()
        data = {"step": "dept_action", "dept_action": action.pk, "dept_cause": "x", "dept_text": "y"}
        for u in (feedback, self.user("o", "other", [self.factory])):
            self.client.force_login(u)
            self.assertEqual(self.client.post(self.url(c), data).status_code, 403)

    def test_the_keeper_opens_only_what_was_put_on_the_warehouse(self):
        c, other = self.new(), self.new()
        self.ask(c, self.stores)
        self.client.force_login(self.keeper)
        self.assertEqual(self.client.get(self.url(c)).status_code, 200)
        self.assertEqual(self.client.get(self.url(other)).status_code, 403)

    def test_someone_with_sales_branches_answers_for_them_only(self):
        here, there = self.user("k2", "keeper", [self.bahr]), self.user("k3", "keeper", [self.shorouk])
        c = self.new()
        self.ask(c, self.stores)
        self.assertEqual((len(self.notes(here)), len(self.notes(there))), (1, 0))
        self.client.force_login(there)
        self.assertEqual(self.client.get(self.url(c)).status_code, 403)

    def test_a_department_with_nobody_warns_and_can_be_unticked(self):
        c = self.new()
        self.assertContains(self.ask(c, self.empty), "مفيش حد شغال في وظايفها")
        self.ask(c)
        self.assertEqual((c.dept_actions.count(), DeletedRecord.objects.count()), (0, 0))

    def test_stage_waits_for_the_department_after_the_feedback(self):
        c = self.new()
        self.ask(c, self.stores)
        c = Complaint.objects.get(pk=c.pk)
        self.assertEqual(c.stage[0], "feedback")   # the customer's call doesn't wait
        self.assertTrue(Complaint.objects.filter(_stage_q("dept"), pk=c.pk).exists())
        Complaint.objects.filter(pk=c.pk).update(feedback="تم حل الشكوى بشكل مرضي")
        c = Complaint.objects.get(pk=c.pk)
        self.assertEqual(c.stage[0], "dept")
        self.assertFalse(Complaint.objects.filter(_stage_q("done")).exists())
        page = self.client.get(reverse("complaints") + "?stage=dept")
        self.assertContains(page, "مستني المخازن")
        ComplaintDeptAction.objects.update(action="تم")
        self.assertEqual(Complaint.objects.get(pk=c.pk).stage[0], "done")
        self.assertTrue(Complaint.objects.filter(_stage_q("done")).exists())

    def test_set_while_recording(self):
        c = self.new(ask_dept=[self.stores.pk], root_cause="خامة تالفة")
        self.assertEqual((c.root_cause, c.dept_actions.get().department), ("خامة تالفة", self.stores))
        self.assertEqual(len(self.notes(self.keeper)), 1)

    def test_delivery_replies_on_its_complaints(self):
        delivery = ComplaintResponsible.objects.get(name="الطيار").department
        delivery.replies_complaints = True
        delivery.save()
        dm = self.user("dm", "delivery_manager")
        bm = self.user("bm", "branch_manager", [self.bahr])
        c = self.new(responsible="الطيار", driver="مندوب")
        self.client.force_login(dm)
        self.assertContains(self.client.get(self.url(c)), 'name="reply_text"')
        data = {"step": "reply", "reply_dept": delivery.pk, "reply_text": "الأوردر خرج متأخر من الفرع"}
        self.client.post(self.url(c), {**data, "reply_text": " "})
        self.assertEqual(c.dept_replies.count(), 0)
        self.client.post(self.url(c), data)
        self.assertEqual((c.dept_replies.get().by, c.dept_replies.get().department), (dm, delivery))
        self.assertTrue(any("خرج متأخر" in t for t in self.notes(self.sup)))
        self.assertEqual(Complaint.objects.get(pk=c.pk).stage[0], "feedback")   # nothing waits for it
        # the branch reads it but doesn't reply for delivery
        self.client.force_login(bm)
        page = self.client.get(self.url(c))
        self.assertContains(page, "خرج متأخر")
        self.assertNotContains(page, 'name="reply_text"')
        self.assertEqual(self.client.post(self.url(c), data).status_code, 403)
        # a complaint that isn't delivery's
        other = self.new()
        self.client.force_login(dm)
        self.assertEqual(self.client.post(self.url(other), data).status_code, 403)
        # switched off from the settings
        self.client.force_login(self.admin_user)
        self.client.post(reverse("complaint_settings"), {"tab": "resp", "what": "dept", "pk": delivery.pk,
                                                         "action": "save", "roles": delivery.complaint_roles})
        self.client.force_login(dm)
        self.assertEqual(self.client.post(self.url(c), data).status_code, 403)

    def test_settings_change_it(self):
        c = self.new()
        # a department that doesn't receive complaints isn't offered; a stopped root cause neither
        Department.objects.filter(pk=self.stores.pk).update(takes_complaints=False)
        ComplaintOption.objects.filter(name="خامة تالفة").update(active=False)
        self.ask(c, self.stores, root_cause="خامة تالفة")
        c.refresh_from_db()
        self.assertEqual((c.root_cause, c.dept_actions.count()), ("", 0))
        # the alert switched off
        Department.objects.filter(pk=self.stores.pk).update(takes_complaints=True)
        AlertSetting.objects.update_or_create(key="complaints.dept_asked", defaults={"on": False})
        self.ask(c, self.stores)
        self.assertEqual((c.dept_actions.count(), self.notes(self.keeper)), (1, []))

    def test_root_causes_on_the_dashboard_and_the_excel(self):
        c = self.new()
        self.ask(c, self.stores, root_cause="خامة تالفة")
        self.client.force_login(self.admin_user)
        page = self.client.get(reverse("complaint_dashboard"))
        self.assertEqual([(r["name"], r["n"]) for r in page.context["by_root"]], [("خامة تالفة", 1)])
        self.assertEqual(self.client.get(reverse("complaints") + "?export=xlsx").status_code, 200)

    def test_food_safety_note_for_the_call_centre(self):
        t = ComplaintType.objects.get(name="سلامة غذاء")
        ComplaintType.objects.filter(pk=t.pk).update(safety_pool=False, staff_note="")
        self.client.force_login(self.admin_user)
        save = {"tab": "types", "what": "type", "pk": t.pk, "action": "save", "name": t.name, "active": "1",
                "safety_pool": "1", "resp": [r.pk for r in t.responsibles.all()], "staff_note": ""}
        self.client.post(reverse("complaint_settings"), save)   # a new food-safety type starts with the usual note
        c = self.new(type=t.name, cause="جسم غريب")
        for url in (reverse("complaint_new"), self.url(c) + "?new=1", self.url(c)):
            self.client.force_login(self.sup)
            page = self.client.get(url)
            text = page.content.decode() + str([x["note"] for x in page.context.get("types") or []])
            self.assertIn("لازم يرجع تاني", text)
        self.client.force_login(self.user("bm", "branch_manager", [self.bahr]))
        self.assertNotContains(self.client.get(self.url(c)), "لازم يرجع تاني")
        self.client.force_login(self.admin_user)   # changed, then emptied, from the settings
        self.client.post(reverse("complaint_settings"), {**save, "staff_note": "اطلب صورة المنتج"})
        self.assertContains(self.client.get(self.url(c)), "اطلب صورة المنتج")
        self.client.post(reverse("complaint_settings"), save)
        self.assertEqual(ComplaintType.objects.get(pk=t.pk).staff_note, "")
