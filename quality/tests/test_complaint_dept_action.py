"""Which complaints ask the department responsible for a corrective action: only the types that ask for one (سلامة
الغذاء). On the others the department is told and the root cause is kept, and an action asked before is cancelled."""
from importlib import import_module

from django.apps import apps
from django.contrib.auth.models import User
from django.urls import reverse

from ..complaints import _stage_q
from ..models import AlertSetting, Branch, Complaint, ComplaintType, DeletedRecord, Department, Notification, Profile, Role
from ..permissions import forget_roles
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

FEEDBACK = "تم حل الشكوى بشكل مرضي"


class DeptActionTests(LoggedIn):
    def setUp(self):
        self.bahr = Branch.objects.create(name="البحر")
        self.stores = Department.objects.create(name="المخازن", takes_complaints=True, complaint_roles=["keeper"])
        Role.objects.create(code="keeper", name="keeper", caps=[])
        forget_roles()
        self.keeper = self.user("keeper1", "keeper")
        self.sup = self.user("sup", "cs_supervisor")

    def user(self, name, role):
        u = User.objects.create_user(name, password="x", first_name=name)
        Profile.objects.create(user=u, role=role)
        return u

    def new(self, type="جودة", cause="جودة", **extra):
        self.client.force_login(self.sup)
        self.client.post(reverse("complaint_new"), {
            "phone": "01000000055", "customer": "عميل", "branch": self.bahr.pk, "channel": "Hotline", "type": type,
            "cause": cause, "responsible": "الفرع - تجهيز", "details": "طعم متغير", "action": "إرسال النواقص",
            "reply": "تقبل الاعتذار", "compensated": "0", "ask_dept": [self.stores.pk], "ask_note": "راجعوا التبريد",
            "root_note": "التلاجة واقفة", **extra})
        return Complaint.objects.latest("id")

    def page(self, c, user):
        self.client.force_login(user)
        return self.client.get(reverse("complaint_detail", args=[c.pk]))

    def told(self):
        return list(Notification.objects.filter(user=self.keeper).values_list("text", flat=True))

    def test_the_department_is_told_but_owes_nothing(self):
        c = self.new()
        self.assertEqual((c.root_note, c.dept_actions.get().department), ("التلاجة واقفة", self.stores))
        self.assertIn("المسؤولية على المخازن", self.told()[0])
        self.assertNotIn("إجراء تصحيحي", self.told()[0])
        Complaint.objects.filter(pk=c.pk).update(feedback=FEEDBACK)
        self.assertEqual(Complaint.objects.get(pk=c.pk).stage[0], "done")
        self.assertFalse(Complaint.objects.filter(_stage_q("dept")).exists())
        self.assertTrue(Complaint.objects.filter(_stage_q("done"), pk=c.pk).exists())
        page = self.page(c, self.keeper)   # still opens it, reads the note and may write in «المتابعات»
        self.assertContains(page, "راجعوا التبريد")
        self.assertContains(page, 'name="reply_text"')
        self.assertNotContains(page, 'name="dept_text"')
        self.assertNotContains(page, "طلب إجراء تصحيحي")
        r = self.client.post(reverse("complaint_detail", args=[c.pk]), {
            "step": "dept_action", "dept_action": c.dept_actions.get().pk, "dept_cause": "x", "dept_text": "y"})
        self.assertEqual(r.status_code, 403)

    def test_food_safety_still_asks_for_it(self):
        c = self.new("سلامة غذاء", "جسم غريب")
        self.assertIn("مطلوب إجراء تصحيحي", self.told()[0])
        self.assertEqual([d.name for d in c.waiting_departments], ["المخازن"])
        self.assertContains(self.page(c, self.keeper), 'name="dept_text"')

    def test_the_type_is_changed_from_the_settings(self):
        self.client.force_login(self.user("admin2", "admin"))
        t = ComplaintType.objects.get(name="جودة")
        url = reverse("complaint_settings")
        self.assertContains(self.client.get(f"{url}?tab=types&t={t.pk}"), 'name="asks_dept_action"')
        self.client.post(url, {"tab": "types", "what": "type", "action": "save", "pk": t.pk, "name": t.name,
                               "active": "1", "asks_dept_action": "1", "order": t.order,
                               "resp": [r.pk for r in t.responsibles.all()]})
        self.assertEqual([d.name for d in self.new().waiting_departments], ["المخازن"])

    def test_an_action_written_before_is_cancelled_but_kept(self):
        c = self.new()
        c.dept_actions.update(cause="التلاجة", action="اتصلحت الأسبوع اللي فات", written_by=self.keeper)
        self.assertNotContains(self.page(c, self.sup), "اتصلحت الأسبوع اللي فات")
        self.assertEqual(c.dept_actions.get().action, "اتصلحت الأسبوع اللي فات")
        # it no longer holds the responsibility in place; taken off, a copy is in «المحذوفات»
        self.client.post(reverse("complaint_detail", args=[c.pk]), {"step": "cause", "root_note": "التلاجة واقفة"})
        self.assertEqual((c.dept_actions.count(), DeletedRecord.objects.count()), (0, 1))

    def test_the_migration_keeps_it_for_food_safety_only(self):
        ComplaintType.objects.update(asks_dept_action=False)
        rows = {}
        for name, type, safety in (("other", "جودة", False), ("food", "سلامة غذاء", True), ("sheet", "سلامة غذاء", False)):
            rows[name] = Complaint.objects.create(branch=self.bahr, date="2026-12-01", phone="1", channel="Hotline",
                                                  type=type, cause="x", responsible="x", details="x", safety=safety)
        AlertSetting.objects.create(key="complaints.dept_asked", on=False)
        import_module("quality.migrations.0143_complaint_dept_action_start").start(apps, None)
        asks = {name: Complaint.objects.get(pk=c.pk).dept_action_required for name, c in rows.items()}
        self.assertEqual(asks, {"other": False, "food": True, "sheet": True})
        self.assertEqual(list(ComplaintType.objects.filter(asks_dept_action=True).values_list("name", flat=True)),
                         ["سلامة غذاء"])
        self.assertFalse(AlertSetting.objects.get(key="complaints.dept_told").on)
