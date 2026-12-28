"""Two people on one complaint at the same time: what one saved isn't lost when the other saves, and a department's
first action is told once."""
import threading
from unittest import mock, skipUnless

from django.contrib.auth.models import User
from django.db import connection
from django.test import Client, TransactionTestCase
from django.urls import reverse

from ..complaints import form_page
from ..models import Branch, Complaint, ComplaintDeptAction, Department, Notification, Profile
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


def form_data(branch, **extra):
    """What the complaint form sends."""
    return {"phone": "01000000055", "date": "2026-01-05", "customer": "علا", "branch": branch.pk, "channel": "Hotline", "order_time": "23:39",
            "complaint_time": "00:45", "type": "نقص عدد", "cause": "خطأ موظف فرع", "responsible": "الفرع - تعبئة",
            "details": "ناقص بطاطس", "action": "إرسال النواقص", "reply": "تقبل الاعتذار", "compensated": "0", **extra}


class SavedMeanwhileTests(LoggedIn):
    def setUp(self):
        self.branch = Branch.objects.create(name="البحر")
        self.client.post(reverse("complaint_new"), form_data(self.branch))
        self.c = Complaint.objects.get()
        self.url = reverse("complaint_edit", args=[self.c.pk])

    def seen(self):
        return self.client.get(self.url).context["seen"]

    def test_the_form_is_stopped_when_somebody_changed_what_it_shows(self):
        seen = self.seen()
        Complaint.objects.update(details="تفاصيل زميلي")
        r = self.client.post(self.url, form_data(self.branch, seen=seen, details="تفاصيلي"))
        self.assertContains(r, "حد عدّل الشكوى دي بعد ما فتحتها")
        self.assertContains(r, "تفاصيلي")   # what was typed is still there
        self.c.refresh_from_db()
        self.assertEqual(self.c.details, "تفاصيل زميلي")
        # saving again, knowing it: it's saved
        self.client.post(self.url, form_data(self.branch, seen=r.context["seen"], details="تفاصيلي"))
        self.c.refresh_from_db()
        self.assertEqual(self.c.details, "تفاصيلي")

    def test_saving_the_form_twice_in_a_row_works(self):
        for text in ("أول", "تاني"):
            r = self.client.post(self.url, form_data(self.branch, seen=self.seen(), details=text))
            self.assertRedirects(r, reverse("complaint_detail", args=[self.c.pk]))

    def test_feedback_saved_while_the_form_is_saving_stays(self):
        """The form reads the complaint, then works on the photos: feedback saved in between isn't written over."""
        def feedback_now(user, c, *args):
            Complaint.objects.filter(pk=self.c.pk).update(feedback="راضي", feedback_note="كلمته")
            return may_change(user, c, *args)
        may_change, seen = form_page.may_change, self.seen()
        with mock.patch.object(form_page, "may_change", feedback_now):
            r = self.client.post(self.url, form_data(self.branch, seen=seen, details="جديد"))
        self.assertEqual(r.status_code, 302)
        self.c.refresh_from_db()
        self.assertEqual((self.c.details, self.c.feedback, self.c.feedback_note), ("جديد", "راضي", "كلمته"))


@skipUnless(connection.vendor == "postgresql", "needs a database that locks rows")
class SameMomentTests(TransactionTestCase):
    def test_the_first_action_of_a_department_is_told_once(self):
        boss = User.objects.create_superuser("boss", "", "x")
        teller = User.objects.create_user("quality")
        Profile.objects.create(user=teller, role="quality_manager", all_branches=True)
        dept = Department.objects.create(name="المخازن", takes_complaints=True)
        c = Complaint.objects.create(branch=Branch.objects.create(name="البحر"), date="2026-01-01", created_by=teller,
                                     phone="01000000055", type="سلامة غذاء", dept_action_required=True)
        action = ComplaintDeptAction.objects.create(complaint=c, department=dept)
        start = threading.Barrier(4)

        def write():
            client = Client()
            client.force_login(boss)
            start.wait()
            client.post(reverse("complaint_detail", args=[c.pk]),
                        {"step": "dept_action", "dept_action": action.pk, "dept_cause": "سبب", "dept_text": "إجراء"})
            connection.close()

        people = [threading.Thread(target=write) for _ in range(4)]
        for p in people:
            p.start()
        for p in people:
            p.join()
        self.assertEqual(c.events.filter(text__contains="كتبت الإجراء").count(), 1)
        self.assertLessEqual(Notification.objects.filter(user=teller).count(), 1)
