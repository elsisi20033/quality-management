"""«تنبيهات الشكاوى» (quality/complaints/alerts.py, saved through quality/alerts/): switching a complaint alert off,
sending it to other people and changing its text from «إعدادات الشكاوى › التنبيهات» changes what is sent."""
from django.contrib.auth.models import User
from django.urls import reverse

from .. import alerts as engine
from ..complaints import alerts
from ..models import AlertSetting, Branch, Complaint, Notification, Profile
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class ComplaintAlertTests(LoggedIn):
    def setUp(self):
        self.bahr = Branch.objects.create(name="البحر")
        self.bm = self.user("bm", "branch_manager", [self.bahr])
        self.dm = self.user("dm", "delivery_manager")

    def user(self, name, role, branches=()):
        u = User.objects.create_user(name, password="x", first_name=name)
        Profile.objects.create(user=u, role=role).branches.set(branches)
        return u

    def new(self):
        """Record a complaint on the branch (its department: «إدارة التشغيل» = the branch manager)."""
        self.client.force_login(self.admin_user)
        self.client.post(reverse("complaint_new"), {
            "phone": "01000000055", "customer": "عميل", "branch": self.bahr.pk, "channel": "Hotline",
            "type": "نقص عدد", "cause": "خطأ موظف فرع", "responsible": "الفرع - تعبئة", "details": "ناقص",
            "action": "إرسال النواقص", "reply": "تم إرضاؤه بالتعويض", "compensated": "1",
            "comp_type": "منتج بديل/مجاني", "comp_cost": "150"})
        return Complaint.objects.latest("id")

    def save(self, code, **data):
        self.client.force_login(self.admin_user)
        return self.client.post(reverse("alert_save"), {"key": f"complaints.{code}", "action": "save",
                                                         "next": reverse("complaint_settings") + "?tab=alerts", **data})

    def texts(self, user):
        return list(Notification.objects.filter(user=user).values_list("text", flat=True))

    def test_the_tab_lists_every_alert(self):
        self.client.force_login(self.admin_user)
        r = self.client.get(reverse("complaint_settings") + "?tab=alerts")
        for a in alerts.ALERTS:
            self.assertContains(r, a.name)

    def test_defaults_are_used_until_changed(self):
        c = self.new()
        self.assertEqual(self.texts(self.bm), [f"💬 شكوى جديدة على البحر: نقص عدد — {c.cause}"])

    def test_switched_off_sends_nothing(self):
        self.save("new", to="department", text="")   # «on» not ticked
        self.new()
        self.assertEqual(self.texts(self.bm), [])

    def test_other_people_and_text(self):
        self.save("new", on="1", to=["role:delivery_manager"], text="شكوى رقم {رقم} على {الفرع} — {مش_موجود}")
        c = self.new()
        self.assertEqual(self.texts(self.bm), [])
        self.assertEqual(self.texts(self.dm), [f"شكوى رقم {c.pk} على البحر — {{مش_موجود}}"])

    def test_unknown_people_are_dropped_and_reset_brings_the_default_back(self):
        self.save("charge", on="1", to=["branch", "nobody", "role:no_such_job"], text="")
        a = engine.alert("complaints.charge")
        self.assertEqual(alerts.setting("charge"), {"on": True, "to": ["branch"], "text": a.text})
        self.client.post(reverse("alert_save"), {"key": "complaints.charge", "action": "reset"})
        self.assertFalse(AlertSetting.objects.filter(key="complaints.charge").exists())
        self.assertEqual(alerts.setting("charge"), {"on": True, "to": a.to, "text": a.text})

    def test_too_long_text_is_refused(self):
        self.save("new", on="1", to="department", text="x" * 300)
        self.assertFalse(AlertSetting.objects.filter(key="complaints.new").exists())

    def test_only_who_may_edit_the_settings(self):
        self.client.force_login(self.bm)
        r = self.client.post(reverse("alert_save"), {"key": "complaints.new", "action": "save"})
        self.assertEqual(r.status_code, 403)
        self.assertFalse(AlertSetting.objects.filter(key="complaints.new").exists())
