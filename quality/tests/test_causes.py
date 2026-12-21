"""quality/causes/: «نوع السبب» in the corrective action, sending an item to the department responsible for its cause
(«بنود الإدارات», its answer and its late alert), «اتنفذ فعلاً؟» in the next visit, the escalation of a branch that
keeps closing visits without an action, and the «أنواع الأسباب» page. Each with its setting switched off."""
import datetime

from django.urls import reverse
from django.utils import timezone

from .. import causes, workflow
from ..models import ApprovalPolicy, CauseType, CorrectiveAction, DeletedRecord, Department, Evaluation, Role
from ..permissions import forget_roles
from .helpers import ApprovalSetup, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class _Causes(ApprovalSetup):
    """The approval's people (ApprovalSetup), a maintenance department with one person, and two cause types."""

    def setUp(self):
        super().setUp()
        self.maint = Department.objects.create(name="الصيانة")
        Role.objects.create(code="tech", name="فني صيانة", department=self.maint,
                            caps=["dept_items.view", "dept_items.edit"], parent=Role.objects.get(code="admin"))
        forget_roles()
        self.tech = self.user("tech1", "tech", [self.branch])
        self.own = CauseType.objects.create(name="تقصير من الفرع", order=1)
        self.repair = CauseType.objects.create(name="صيانة", department=self.maint, order=2)

    def set_policy(self, **values):
        workflow.policy("quality")   # makes the row if there is none yet
        ApprovalPolicy.objects.filter(kind="quality").update(**values)

    def approved(self, ra=0, rb=2, date=None):
        self.save_visit(ra=ra, rb=rb, date=date)
        e = Evaluation.objects.get(date=date or self.date)
        self.approve(e)
        e.refresh_from_db()
        return e

    def write(self, e, cause_type=None, preventive="جدول تنظيف يومي"):
        """The branch manager sends the action with this cause type on every item (none = not chosen)."""
        extra = {f"cause_type_{a.pk}": str(cause_type.pk) if cause_type else "" for a in e.actions.all()}
        self.client.force_login(self.bm)
        data = {"action": "submit", **extra}
        for a in e.actions.all():
            data.update({f"cause_{a.pk}": "الثلاجة عطلانة", f"immediate_{a.pk}": "اتنقلت المنتجات",
                         f"preventive_{a.pk}": preventive, f"owner_{a.pk}": "مشرف الوردية",
                         f"due_{a.pk}": (self.date + datetime.timedelta(days=3)).isoformat()})
        return self.client.post(reverse("capa", args=[e.pk]), data)


class CauseTypeTests(_Causes):

    def test_the_cause_type_is_asked_for_when_the_list_is_on(self):
        e = self.approved()
        self.write(e)                                  # no cause type chosen
        e.refresh_from_db()
        self.assertEqual(e.status, "capa")             # not sent
        a = e.actions.get()
        r = self.client.post(reverse("capa_item_save", args=[e.pk, a.pk]), {f"cause_type_{a.pk}": str(self.own.pk)})
        self.assertNotIn("نوع السبب", r.json()["missing"])
        self.write(e, self.own)
        e.refresh_from_db()
        self.assertEqual(e.status, "capa_review")
        self.assertEqual(e.actions.get().cause_type, self.own)

    def test_switched_off_it_isnt_asked_for(self):
        self.set_policy(cause_types=False)
        e = self.approved()
        self.write(e)
        e.refresh_from_db()
        self.assertEqual(e.status, "capa_review")

    def test_an_empty_list_asks_nothing(self):
        CauseType.objects.all().delete()
        e = self.approved()
        self.write(e)
        e.refresh_from_db()
        self.assertEqual(e.status, "capa_review")

    def test_the_form_lists_the_types_and_their_department(self):
        e = self.approved()
        self.client.force_login(self.bm)
        html = self.client.get(reverse("capa", args=[e.pk])).content.decode()
        self.assertIn("نوع السبب", html)
        self.assertIn("يتبعت لـالصيانة", html)


class DepartmentRoutingTests(_Causes):

    def test_an_item_goes_to_its_department_without_a_preventive_action(self):
        e = self.approved()
        self.write(e, self.repair, preventive="")      # the department answers instead
        e.refresh_from_db()
        self.assertEqual(e.status, "capa_review")
        a = e.actions.get()
        self.assertEqual(a.dept, self.maint)
        self.assertTrue(any("الصيانة" in n and "📥" in n for n in self.notes(self.tech)))

    def test_the_department_answers_and_the_branch_manager_is_told(self):
        e = self.approved()
        self.write(e, self.repair, preventive="")
        a = e.actions.get()
        self.client.force_login(self.tech)
        page = self.client.get(reverse("dept_items"), follow=True).content.decode()
        self.assertIn("نظافة الثلاجة", page)
        self.client.post(reverse("dept_item_answer", args=[a.pk]), {"reply": "اتغير الكمبروسر"})
        a.refresh_from_db()
        self.assertEqual(a.dept_reply, "اتغير الكمبروسر")
        self.assertIsNotNone(a.dept_done_at)
        self.assertTrue(any("اتغير الكمبروسر" in n for n in self.notes(self.bm)))

    def test_someone_outside_the_department_cant_answer(self):
        e = self.approved()
        self.write(e, self.repair, preventive="")
        a = e.actions.get()
        self.client.force_login(self.bm)
        self.assertEqual(self.client.post(reverse("dept_item_answer", args=[a.pk]), {"reply": "x"}).status_code, 403)
        # their own department (operations) has nothing: the maintenance item isn't on their page
        self.assertNotIn("نظافة الثلاجة", self.client.get(reverse("dept_items"), follow=True).content.decode())

    def test_switched_off_nothing_is_sent_and_the_preventive_action_is_asked_for(self):
        self.set_policy(dept_routing=False)
        e = self.approved()
        self.write(e, self.repair, preventive="")
        e.refresh_from_db()
        self.assertEqual(e.status, "capa")             # the preventive action is missing
        self.write(e, self.repair)
        self.assertIsNone(e.actions.get().dept)

    def test_late_department_is_told_once_after_its_hours(self):
        self.set_policy(dept_hours=5, working_days=False)
        e = self.approved()
        self.write(e, self.repair, preventive="")
        a = e.actions.get()
        self.assertEqual(causes.sweep_departments(a.dept_at + datetime.timedelta(hours=4)), 0)
        self.assertEqual(causes.sweep_departments(a.dept_at + datetime.timedelta(hours=6)), 1)
        self.assertEqual(causes.sweep_departments(a.dept_at + datetime.timedelta(hours=9)), 0)
        self.assertTrue(any("⏰" in n and "الصيانة" in n for n in self.notes(self.tech)))
        self.assertTrue(any("الصيانة" in n for n in self.notes(self.ops)))   # the copies: operations at first


class VerifyTests(_Causes):

    def closed_visit(self, days_ago=8):
        day = timezone.localdate() - datetime.timedelta(days=days_ago)
        e = self.approved(date=day)
        self.write(e, self.own)
        self.client.force_login(self.qm)
        self.client.post(reverse("capa", args=[e.pk]), {"action": "accept"})
        e.refresh_from_db()
        self.assertEqual(e.status, "closed")
        return e

    def test_the_next_visit_checks_the_action_and_not_done_tells_the_branch_manager(self):
        old = self.closed_visit()
        self.save_visit(ra=2, rb=2)                    # the next visit, by the inspector
        new = Evaluation.objects.get(date=self.date)
        self.client.force_login(self.insp)
        page = self.client.get(reverse("detail", args=[new.pk])).content.decode()
        self.assertIn("اتنفذ فعلاً؟", page)
        a = old.actions.get()
        self.client.post(reverse("capa_verify", args=[new.pk]),
                         {f"verify_{a.pk}": "not_done", f"verify_note_{a.pk}": "الجدول مش متعلق"})
        a.refresh_from_db()
        self.assertEqual((a.verify, a.verify_in), ("not_done", new))
        self.assertTrue(any("متنفذش" in n and "الجدول مش متعلق" in n for n in self.notes(self.bm)))

    def sync(self, visit, data):
        """The answers as verify.js / offline.js send them."""
        return self.client.post(reverse("capa_verify", args=[visit.pk]), data, HTTP_X_ENTRY_SYNC="1")

    def test_uploaded_from_the_phone_saves_once_and_leaves_alone_what_wasnt_sent(self):
        a = self.closed_visit().actions.get()
        self.save_visit(ra=2, rb=2)
        new = Evaluation.objects.get(date=self.date)
        self.client.force_login(self.insp)
        told = len(self.notes(self.bm))
        for _ in range(2):                             # the answer got lost, so the phone sent it again
            r = self.sync(new, {f"verify_{a.pk}": "not_done", f"verify_note_{a.pk}": "مش متعلق", "offline": "1"})
            self.assertEqual(r.json()["url"], reverse("detail", args=[new.pk]))
        self.assertEqual(len(self.notes(self.bm)), told + 1)
        self.sync(new, {"offline": "1"})               # an action that wasn't sent keeps its answer
        a.refresh_from_db()
        self.assertEqual((a.verify, a.verify_note), ("not_done", "مش متعلق"))

    def test_an_upload_that_cant_be_saved_is_refused_so_it_doesnt_wait_forever(self):
        a = self.closed_visit().actions.get()
        self.save_visit(ra=2, rb=2)
        new = Evaluation.objects.get(date=self.date)
        self.client.force_login(self.insp)
        r = self.sync(new, {f"verify_{a.pk}": "done", "verify_999999": "done"})
        self.assertEqual(r.status_code, 422)           # one isn't on the list …
        a.refresh_from_db()
        self.assertEqual(a.verify, "done")             # … the other is saved
        self.set_policy(verify=False)
        self.assertEqual(self.sync(new, {f"verify_{a.pk}": "not_done"}).status_code, 422)
        self.assertEqual(self.sync(Evaluation(pk=999999), {}).status_code, 422)   # a visit that is gone

    def test_switched_off_nothing_is_asked(self):
        self.closed_visit()
        self.set_policy(verify=False)
        self.save_visit(ra=2, rb=2)
        new = Evaluation.objects.get(date=self.date)
        self.client.force_login(self.insp)
        self.assertNotIn("اتنفذ فعلاً؟", self.client.get(reverse("detail", args=[new.pk])).content.decode())
        self.assertEqual(self.client.post(reverse("capa_verify", args=[new.pk]), {}).status_code, 403)

    def test_older_than_the_effect_days_isnt_listed(self):
        self.closed_visit(days_ago=8)
        self.set_policy(effect_days=5)
        self.save_visit(ra=2, rb=2)
        new = Evaluation.objects.get(date=self.date)
        self.assertEqual(causes.verify_rows(self.insp, new), [])


class HabitTests(_Causes):

    def missed(self, days_ago):
        e = self.approved(date=timezone.localdate() - datetime.timedelta(days=days_ago))
        Evaluation.objects.filter(pk=e.pk).update(status="closed", capa_missed=True)
        return Evaluation.objects.get(pk=e.pk)

    def test_the_third_missed_visit_in_the_period_is_escalated(self):
        self.assertFalse(causes.check_habit(self.missed(5)))
        self.assertFalse(causes.check_habit(self.missed(4)))
        self.assertTrue(causes.check_habit(self.missed(3)))
        self.assertTrue(any("قفل 3 زيارات" in n for n in self.notes(self.ops)))

    def test_the_count_comes_from_the_settings(self):
        self.set_policy(habit_count=0)
        for d in (5, 4, 3):
            self.assertFalse(causes.check_habit(self.missed(d)))
        self.set_policy(habit_count=1)
        self.assertTrue(causes.check_habit(self.missed(2)))


class CauseTypesPageTests(_Causes):

    def test_add_edit_and_delete_a_type(self):
        self.client.force_login(self.qm)
        self.client.post(reverse("cause_types"), {"action": "add", "name": "ثلج", "department": str(self.maint.pk)})
        t = CauseType.objects.get(name="ثلج")
        self.assertEqual(t.department, self.maint)
        self.client.post(reverse("cause_types"), {"action": "save", "id": t.pk, "name": "الثلج", "department": "",
                                                  "order": "9"})
        t.refresh_from_db()
        self.assertEqual((t.name, t.department, t.active, t.order), ("الثلج", None, False, 9))
        self.client.post(reverse("cause_types"), {"action": "delete", "id": t.pk})
        self.assertFalse(CauseType.objects.filter(pk=t.pk).exists())
        self.assertTrue(DeletedRecord.objects.filter(object_label__contains="الثلج").exists())

    def test_only_with_the_approval_settings_permission(self):
        self.client.force_login(self.bm)
        self.assertEqual(self.client.get(reverse("cause_types")).status_code, 403)
        self.assertEqual(CorrectiveAction.objects.count(), 0)
