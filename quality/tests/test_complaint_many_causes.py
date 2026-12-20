"""A complaint with more than one cause and more than one responsible: the form, the limit set on each problem type
(«إعدادات الشكاوى»), who is told, and the counts on the list and the dashboard."""
import json

from django.contrib.auth.models import User
from django.urls import reverse

from ..models import Branch, Complaint, ComplaintType, Notification, Profile
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class ManyCausesTests(LoggedIn):

    def setUp(self):
        self.bahr = Branch.objects.create(name="البحر")

    def user(self, name, role, branches=()):
        u = User.objects.create_user(name, password="x", first_name=name)
        p = Profile.objects.create(user=u, role=role)
        p.branches.set(branches)
        return u

    def data(self, **extra):
        d = {"phone": "01000000055", "customer": "علا", "branch": self.bahr.pk, "channel": "Hotline",
             "type": "نقص عدد", "cause": "خطأ موظف فرع", "responsible": "الفرع - تعبئة",
             "details": "ناقص بطاطس", "action": "إرسال النواقص", "reply": "تقبل الاعتذار", "compensated": "0"}
        d.update(extra)
        return d

    def test_saves_the_other_causes_and_responsibles(self):
        r = self.client.post(reverse("complaint_new"), self.data(
            extra_cause=["خطأ في تسجيل الطلب", "خطأ موظف فرع", "مش موجود"],   # the main one and a wrong name are left out
            extra_responsible=["الكول سنتر"]))
        self.assertEqual(r.status_code, 302)
        c = Complaint.objects.get()
        self.assertEqual(c.extra_causes, ["خطأ في تسجيل الطلب"])
        self.assertEqual(c.extra_responsibles, ["الكول سنتر"])
        self.assertEqual(c.department, "إدارة التشغيل")   # the main responsible decides the department
        html = self.client.get(reverse("complaint_detail", args=[c.pk])).content.decode()
        self.assertIn("خطأ موظف فرع، خطأ في تسجيل الطلب", html)
        self.assertIn("الفرع - تعبئة، الكول سنتر", html)
        # editing shows them ticked, and unticking them all leaves only the main ones
        page = self.client.get(reverse("complaint_edit", args=[c.pk])).content.decode()
        self.assertIn('id="cmpExtraCauses" type="application/json">' + json.dumps(["خطأ في تسجيل الطلب"]), page)
        self.client.post(reverse("complaint_edit", args=[c.pk]), self.data(date=c.date.isoformat()))
        c.refresh_from_db()
        self.assertEqual((c.extra_causes, c.extra_responsibles), ([], []))

    def test_driver_asked_when_any_responsible_asks(self):
        self.client.post(reverse("complaint_new"), self.data(extra_responsible=["الطيار"], driver="حسن"))
        self.assertEqual(Complaint.objects.get().driver, "حسن")

    def test_limit_from_the_type_settings(self):
        t = ComplaintType.objects.get(name="نقص عدد")
        t.max_responsibles = 1
        t.save()
        r = self.client.post(reverse("complaint_new"), self.data(extra_responsible=["الكول سنتر"]))
        self.assertContains(r, "أقصى عدد متسببين")
        self.assertFalse(Complaint.objects.exists())
        # changed from «إعدادات الشكاوى»: two are allowed now
        self.client.post(reverse("complaint_settings"), {
            "tab": "types", "what": "type", "action": "save", "pk": t.pk, "name": t.name, "active": "1",
            "max_causes": "2", "max_responsibles": "2",
            "resp": list(t.responsibles.values_list("pk", flat=True))})
        t.refresh_from_db()
        self.assertEqual((t.max_causes, t.max_responsibles), (2, 2))
        self.client.post(reverse("complaint_new"), self.data(extra_responsible=["الكول سنتر"]))
        self.assertEqual(Complaint.objects.get().extra_responsibles, ["الكول سنتر"])
        r = self.client.post(reverse("complaint_new"), self.data(
            phone="01000000066", extra_cause=["خطأ في تسجيل الطلب"], extra_responsible=["الكول سنتر", "الطيار"]))
        self.assertContains(r, "أقصى عدد متسببين")

    def test_every_responsibles_department_is_told(self):
        cs = self.user("csm", "cs_manager")   # «إدارة الكول سنتر»
        self.client.post(reverse("complaint_new"), self.data(extra_responsible=["الكول سنتر"]))
        self.assertTrue(Notification.objects.filter(user=cs).exists())

    def test_counted_once_for_each(self):
        self.client.post(reverse("complaint_new"), self.data(extra_cause=["خطأ في تسجيل الطلب"],
                                                             extra_responsible=["الكول سنتر"]))
        self.client.post(reverse("complaint_new"), self.data(phone="01000000066", cause="خطأ في تسجيل الطلب",
                                                             responsible="الكول سنتر"))
        from ..complaints import _count_names
        by_cause = {r["name"]: r["n"] for r in _count_names(Complaint.objects.all(), "cause", "extra_causes")}
        self.assertEqual(by_cause, {"خطأ في تسجيل الطلب": 2, "خطأ موظف فرع": 1})
        by_resp = {r["name"]: r["n"]
                   for r in _count_names(Complaint.objects.all(), "responsible", "extra_responsibles")}
        self.assertEqual(by_resp, {"الكول سنتر": 2, "الفرع - تعبئة": 1})
        for name in ("complaints", "complaint_dashboard"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)

    def test_a_responsible_used_as_another_is_stopped_not_deleted(self):
        from ..models import ComplaintResponsible
        self.client.post(reverse("complaint_new"), self.data(extra_responsible=["الكول سنتر"]))
        cs = ComplaintResponsible.objects.get(name="الكول سنتر")
        self.client.post(reverse("complaint_settings"), {"tab": "resp", "what": "resp", "action": "delete",
                                                         "pk": cs.pk})
        cs.refresh_from_db()
        self.assertFalse(cs.active)
