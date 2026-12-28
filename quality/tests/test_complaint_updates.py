"""«المتابعات» on a complaint: the call centre writes after a department answered (and after the complaint is finished),
the department writes again, who hears of it, the calls to the customer that don't replace each other, and who may
see the names."""
from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from ..api_more.complaints import data_complaint
from ..models import AlertSetting, Branch, Complaint, Department, Notification, Profile, Role
from ..permissions import forget_roles
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

GOOD, NO_ANSWER = "تم حل الشكوى بشكل مرضي", "العميل مش بيرد"


class ComplaintUpdatesTests(LoggedIn):
    def setUp(self):
        self.bahr = Branch.objects.create(name="البحر")
        self.stores = Department.objects.create(name="المخازن", takes_complaints=True, complaint_roles=["keeper"])
        Role.objects.create(code="keeper", name="keeper", caps=[])
        forget_roles()
        self.keeper = self.user("keeper1", "keeper")
        self.sup = self.user("sup", "cs_supervisor")
        self.bm = self.user("bm", "branch_manager", [self.bahr])
        self.c = Complaint.objects.create(branch=self.bahr, date=timezone.localdate(), phone="01000000055",
                                          channel="Hotline", type="جودة", cause="جودة", responsible="الفرع",
                                          details="طعم متغير", action="اعتذار", reply="تقبل",
                                          dept_action_required=True)
        self.action = self.c.dept_actions.create(department=self.stores, asked_by=self.sup, note="راجعوا التبريد")
        self.url = reverse("complaint_detail", args=[self.c.pk])

    def user(self, name, role, branches=()):
        u = User.objects.create_user(name, password="x", first_name=name)
        Profile.objects.create(user=u, role=role).branches.set(branches)
        return u

    def post(self, user, **data):
        self.client.force_login(user)
        return self.client.post(self.url, data)

    def write(self, user, who, text):
        return self.post(user, step="reply", reply_dept=who, reply_text=text)

    def told(self, user, text):
        return Notification.objects.filter(user=user, text__contains=text).exists()

    def page(self, user):
        self.client.force_login(user)
        return self.client.get(self.url)

    def test_the_call_centre_writes_after_the_department_and_after_it_is_finished(self):
        self.post(self.keeper, step="dept_action", dept_action=self.action.pk, dept_cause="التلاجة", dept_text="اتصلحت")
        Complaint.objects.filter(pk=self.c.pk).update(feedback=GOOD)
        self.assertEqual(Complaint.objects.get(pk=self.c.pk).stage[0], "done")
        self.assertEqual(self.write(self.sup, "care", "اتصلحت إمتى بالظبط؟").status_code, 302)
        self.assertTrue(self.told(self.keeper, "اتصلحت إمتى"))
        # the department answers again, and the one who asked hears of it
        self.write(self.keeper, self.stores.pk, "امبارح الصبح")
        self.assertTrue(self.told(self.sup, "امبارح الصبح"))
        page = self.page(self.sup)
        texts = [x["text"] for x in page.context["updates"]]
        self.assertEqual([texts.index(t) for t in ("راجعوا التبريد", "اتصلحت", "اتصلحت إمتى بالظبط؟", "امبارح الصبح")],
                         sorted(texts.index(t) for t in texts if t))
        self.assertContains(page, "امبارح الصبح")

    def test_the_writer_hears_even_without_setting_responsibility(self):
        fb = self.user("fb", "cs_feedback")
        self.write(self.keeper, self.stores.pk, "أول رد")
        self.assertFalse(self.told(fb, "أول رد"))
        self.write(fb, "care", "عايزين صورة")
        self.write(self.keeper, self.stores.pk, "تاني رد")
        self.assertTrue(self.told(fb, "تاني رد"))

    def test_nobody_writes_under_another_name(self):
        self.assertEqual(self.write(self.keeper, "care", "x").status_code, 403)
        self.assertEqual(self.write(self.sup, self.stores.pk, "x").status_code, 403)
        self.assertEqual(self.write(self.bm, "branch", "x").status_code, 403)   # nothing is asked of the branch
        self.assertEqual(self.c.dept_replies.count(), 0)

    def test_the_branch_writes_when_it_owes_an_action(self):
        Complaint.objects.filter(pk=self.c.pk).update(capa_required=True)
        self.write(self.sup, "care", "مستنيين ردكم")
        self.assertTrue(self.told(self.bm, "مستنيين ردكم"))
        self.write(self.bm, "branch", "بنراجع الكاميرات")
        self.assertTrue(self.told(self.sup, "بنراجع الكاميرات"))
        self.assertContains(self.page(self.sup), "فرع البحر")

    def test_the_permission_and_the_alert_are_changed_from_the_settings(self):
        role = Role.objects.get(code="cs_supervisor")
        self.assertIn("complaint_talk.edit", role.caps)
        AlertSetting.objects.update_or_create(key="complaints.care_reply", defaults={"on": False})
        self.assertIsNone(self.page(self.sup).context["told_sides"])
        self.write(self.sup, "care", "من غير تنبيه")
        self.assertFalse(self.told(self.keeper, "من غير تنبيه"))
        role.caps = [x for x in role.caps if x != "complaint_talk.edit"]
        role.save()
        forget_roles()
        self.assertNotContains(self.page(self.sup), 'name="reply_text"')
        self.assertEqual(self.write(self.sup, "care", "x").status_code, 403)

    def test_a_second_call_keeps_the_first(self):
        fb = self.user("fb", "cs_feedback")
        # a call saved before the calls had their own lines
        Complaint.objects.filter(pk=self.c.pk).update(feedback=NO_ANSWER, feedback_note="رنيت مرتين",
                                                      feedback_at=timezone.now())
        self.assertContains(self.page(fb), "رنيت مرتين")
        self.post(fb, step="feedback", feedback=GOOD, feedback_note="ردت")
        self.c.refresh_from_db()
        self.assertEqual((self.c.feedback, self.c.feedback_note), (GOOD, "ردت"))   # the last one counts
        self.assertEqual([x["result"] for x in self.page(fb).context["updates"] if x.get("result")], [NO_ANSWER, GOOD])

    def test_the_call_centre_names_are_hidden_from_who_may_not_see_them(self):
        self.write(self.sup, "care", "متابعة")
        self.assertIn(self.sup, [x["by"] for x in self.page(self.sup).context["updates"]])
        self.assertNotIn(self.sup, [x["by"] for x in self.page(self.bm).context["updates"]])
        api = data_complaint(None, self.c.pk, lambda p: p.pk, user=self.bm)
        self.assertEqual([x["text"] for x in api["updates"]], ["راجعوا التبريد", "متابعة"])
        self.assertFalse(any("by" in x for x in api["updates"]))
        self.assertEqual(api["department_replies"], [])

    def test_the_excel_has_them(self):
        self.write(self.sup, "care", "متابعة")
        self.client.force_login(self.admin_user)
        self.assertEqual(self.client.get(reverse("complaints") + "?export=xlsx").status_code, 200)
