"""quality/owned/: items another department answers for (e.g. delivery in the quality report). They aren't counted
in the branch's percentage (old reports too), make the department's own percentage, and their problems go to the
department for the corrective action, which the quality manager reviews. Each switch off changes the behaviour."""
import datetime

from django.urls import reverse

from .. import owned, workflow
from ..models import ApprovalPolicy, Department, DeptAction, Evaluation, Role
from ..permissions import forget_roles
from .helpers import ApprovalSetup, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class _Owned(ApprovalSetup):
    """The approval's people (ApprovalSetup) and a delivery department with one person; item «a» is delivery's."""

    def setUp(self):
        super().setUp()
        self.delivery, _ = Department.objects.get_or_create(name="الدليفري")
        Role.objects.create(code="dlv", name="مشرف دليفري", department=self.delivery,
                            caps=["dept_items.view", "dept_items.edit"], parent=Role.objects.get(code="admin"))
        forget_roles()
        self.dlv = self.user("dlv1", "dlv", [self.branch])

    def give_delivery(self):
        owned.set_item_department(self.a, self.delivery.pk)

    def set_policy(self, **values):
        workflow.policy("quality")   # makes the row if there is none yet
        ApprovalPolicy.objects.filter(kind="quality").update(**values)

    def approved(self, ra=0, rb=2):
        self.save_visit(ra=ra, rb=rb)
        e = Evaluation.objects.get(date=self.date)
        self.approve(e)
        e.refresh_from_db()
        return e


class PercentTests(_Owned):

    def test_the_branch_percentage_leaves_out_the_departments_items_old_reports_too(self):
        self.save_visit(ra=0, rb=2)            # a = 0 of 10, b = 10 of 10
        e = Evaluation.objects.get(date=self.date)
        self.assertEqual(e.totals()[2], 50)
        self.give_delivery()                   # given after the report was saved: it follows
        self.assertEqual(e.totals()[2], 100)
        levels = e.owned_totals()
        self.assertEqual([(r["dept"].name, r["pct"]) for r in levels], [("الدليفري", 0)])
        page = self.client.get(reverse("detail", args=[e.pk])).content.decode()
        self.assertIn("مستوى الدليفري", page)
        owned.set_item_department(self.a, None)
        self.assertEqual(e.totals()[2], 50)

    def test_a_new_report_copies_the_items_department(self):
        self.give_delivery()
        self.save_visit(ra=0, rb=2)
        line = Evaluation.objects.get(date=self.date).lines.get(item=self.a)
        self.assertEqual(line.department_id, self.delivery.pk)

    def test_the_department_board_ranks_the_branches_by_its_level(self):
        self.give_delivery()
        self.approved(ra=1, rb=2)
        self.client.force_login(self.qm)
        from ..permissions import can
        if not can(self.qm, "departments.view"):
            self.skipTest("the quality manager can't open department boards here")
        page = self.client.get(reverse("department_board", args=[self.delivery.pk]) + "?p=year").content.decode()
        self.assertIn("مستوى الدليفري في الفروع", page)
        self.assertIn("البستان", page)


class RoutingTests(_Owned):

    def test_a_problem_goes_to_the_department_and_not_to_the_branch_manager(self):
        self.give_delivery()
        e = self.approved(ra=0, rb=2)          # the only problem is delivery's
        self.assertEqual(e.status, "closed")   # nothing for the branch manager
        self.assertFalse(e.actions.exists())
        a = DeptAction.objects.get()
        self.assertEqual((a.dept, a.state), (self.delivery, "open"))
        self.assertTrue(any("📥" in n and "الدليفري" in n for n in self.notes(self.dlv)))

    def test_the_branch_still_answers_its_own_problems(self):
        self.give_delivery()
        e = self.approved(ra=0, rb=0)
        self.assertEqual(e.status, "capa")
        self.assertEqual([a.line.item_id for a in e.actions.all()], [self.b.pk])
        self.assertEqual(DeptAction.objects.count(), 1)

    def test_switched_off_the_branch_manager_answers_it_as_before(self):
        self.set_policy(owned_route=False)
        self.give_delivery()
        e = self.approved(ra=0, rb=2)
        self.assertEqual(e.status, "capa")
        self.assertEqual(e.actions.count(), 1)
        self.assertFalse(DeptAction.objects.exists())


class ActionTests(_Owned):

    def send(self, who=None, **extra):
        a = DeptAction.objects.get()
        self.client.force_login(who or self.dlv)
        data = {"cause": "عجز طيارين", "immediate": "نقل طيار", "preventive": "تعيين طيارين",
                "owner": "مشرف الدليفري", "due": (self.date + datetime.timedelta(days=3)).isoformat(), **extra}
        return self.client.post(reverse("owned_item_send", args=[a.pk]), data)

    def test_the_department_sends_and_the_quality_manager_accepts(self):
        self.give_delivery()
        self.approved()
        self.client.force_login(self.dlv)
        self.assertIn("نظافة الثلاجة", self.client.get(reverse("owned_items"), follow=True).content.decode())
        self.send()
        a = DeptAction.objects.get()
        self.assertEqual(a.state, "sent")
        self.assertTrue(any("بعتت الإجراء" in n for n in self.notes(self.qm)))
        self.client.force_login(self.qm)
        self.assertIn("قبول", self.client.get(reverse("owned_items") + "?state=sent", follow=True).content.decode())
        self.client.post(reverse("owned_item_review", args=[a.pk]), {"action": "accept"})
        a.refresh_from_db()
        self.assertEqual(a.state, "accepted")
        self.assertTrue(any("اتقبل" in n for n in self.notes(self.dlv)))

    def test_a_rejected_action_goes_back_to_the_department(self):
        self.give_delivery()
        self.approved()
        self.send()
        a = DeptAction.objects.get()
        self.client.force_login(self.qm)
        self.client.post(reverse("owned_item_review", args=[a.pk]), {"action": "reject", "reason": "مش كفاية"})
        a.refresh_from_db()
        self.assertEqual((a.state, a.review_note), ("returned", "مش كفاية"))
        self.assertTrue(any("مش كفاية" in n for n in self.notes(self.dlv)))
        self.send(preventive="جدول شيفتات جديد")
        a.refresh_from_db()
        self.assertEqual(a.state, "sent")

    def test_without_the_review_it_is_accepted_when_sent(self):
        self.set_policy(owned_review=False)
        self.give_delivery()
        self.approved()
        self.send()
        self.assertEqual(DeptAction.objects.get().state, "accepted")

    def test_the_three_fields_are_needed_and_outsiders_cant_send(self):
        self.give_delivery()
        self.approved()
        self.send(preventive="")
        self.assertEqual(DeptAction.objects.get().state, "open")
        self.assertEqual(self.send(who=self.bm).status_code, 403)
        self.client.force_login(self.dlv)
        a = DeptAction.objects.get()
        self.assertEqual(self.client.post(reverse("owned_item_review", args=[a.pk]),
                                          {"action": "accept"}).status_code, 403)

    def test_a_late_department_is_told_once_after_its_hours(self):
        self.set_policy(dept_hours=5, working_days=False)
        self.give_delivery()
        self.approved()
        a = DeptAction.objects.get()
        self.assertEqual(owned.sweep(a.asked_at + datetime.timedelta(hours=4)), 0)
        self.assertEqual(owned.sweep(a.asked_at + datetime.timedelta(hours=6)), 1)
        self.assertEqual(owned.sweep(a.asked_at + datetime.timedelta(hours=9)), 0)
        self.assertTrue(any("⏰" in n and "الدليفري" in n for n in self.notes(self.dlv)))


class SettingsTests(_Owned):

    def test_the_items_page_gives_an_item_its_department(self):
        self.save_visit(ra=0, rb=2)
        e = Evaluation.objects.get(date=self.date)
        self.client.force_login(self.qm)
        from ..permissions import can
        if not can(self.qm, "items.edit"):
            self.skipTest("the quality manager can't edit items here")
        self.client.post(reverse("setup"), {"kind": "matrix", "ids": [self.a.pk], f"dept_{self.a.pk}":
                                            str(self.delivery.pk)})
        self.a.refresh_from_db()
        self.assertEqual(self.a.department, self.delivery)
        self.assertEqual(e.totals()[2], 100)
        page = self.client.get(reverse("setup")).content.decode()
        self.assertIn("مسؤولية الدليفري", page)
        self.assertIn("مسؤولية القسم كله", page)   # one choice for every item of a section


class DashboardTests(_Owned):
    """«لوحة المتابعة»: the department's level, its branches and its weakest items, outside the branch numbers."""

    def dashboard(self):
        day = self.date.isoformat()
        self.client.force_login(self.qm)
        return self.client.get(reverse("dashboard") + f"?p=custom&from={day}&to={day}").content.decode()

    def test_the_dashboard_shows_the_departments_level_outside_the_branch_average(self):
        self.give_delivery()
        self.approved(ra=1, rb=2)              # a (delivery) = half, b = full
        page = self.dashboard()
        self.assertIn("مستوى الدليفري", page)
        self.assertIn('data-block="owned"', page)
        self.assertIn("الدليفري في الفروع", page)
        self.assertIn("أكتر بنود الدليفري اللي بتضيّع درجات", page)
        self.assertIn("من غير بنود الدليفري", page)
        self.assertIn("owned-chip", page)      # the mark next to the branch in «ترتيب الفروع»

    def test_the_parts_numbers(self):
        self.give_delivery()
        self.approved(ra=0, rb=2)
        from ..dashboard import build
        from ..models import Branch
        data = build(Branch.objects.filter(pk=self.branch.pk), {"p": "custom", "from": self.date.isoformat(),
                                                               "to": self.date.isoformat()}, self.date)
        self.assertEqual(data["kpi"]["avg"], 100)   # the branch: b only
        parts = owned.dashboard_parts(data)
        self.assertEqual(len(parts), 1)
        part = parts[0]
        self.assertEqual((part["dept"], part["avg"], part["open"]), (self.delivery, 0, 1))
        self.assertEqual(part["rows"][0]["branch"], self.branch.name)
        self.assertEqual(len(part["weak"]), 1)
        self.assertEqual(data["rows"][0]["owned"][0]["avg"], 0)

    def test_nothing_shows_without_department_items(self):
        self.approved(ra=1, rb=2)
        page = self.dashboard()
        self.assertNotIn('data-block="owned"', page)
        self.assertNotIn("owned-kpi", page)

    def test_the_part_follows_the_dashboard_order_setting(self):
        from .. import general
        from ..models import GeneralSettings
        self.addCleanup(general.forget)
        self.give_delivery()
        self.approved(ra=1, rb=2)
        s = GeneralSettings.get()
        s.dash_order = ["owned", "kpi"]
        s.save()
        general.forget()
        page = self.dashboard()
        self.assertLess(page.index('data-block="owned"'), page.index('data-block="kpi"'))
