"""«إدارة تحت إدارة» (الصيانة under التشغيل): who follows, who sees and answers its items; and «بند تكلفة» (إرضاء
العملاء), which only counts complaint costs and is offered nowhere that work is sent to."""
from django.urls import reverse

from .. import causes, workflow
from ..models import CauseType, Department, Role
from ..permissions import department_choices, department_jobs, expand_jobs, forget_roles, own_jobs
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)
from .test_capa_answers import _Answers


def _form(dept, **changes):
    """What the department's page sends."""
    data = {"name": dept.name, "icon": dept.icon, "help": dept.help, "order": dept.order, "active": "on",
            "parent": dept.parent_id or ""}
    return {**data, **changes}


class DepartmentUnderTests(LoggedIn):

    def setUp(self):
        self.ops = Department.objects.get(name="التشغيل")
        self.quality = Department.objects.get(name="الجودة")
        self.maint = Department.objects.create(name="الصيانة", order=50)

    def save(self, dept, **changes):
        r = self.client.post(reverse("department_edit", args=[dept.pk]), _form(dept, **changes))
        dept.refresh_from_db()
        return r

    def test_put_under_another_from_its_page(self):
        self.save(self.maint, parent=self.ops.pk)
        self.assertEqual(self.maint.parent, self.ops)
        self.assertContains(self.client.get(reverse("org")), "تحت التشغيل")
        names = [d.name for d in Department.in_order()]
        self.assertEqual(names.index("الصيانة"), names.index("التشغيل") + 1)   # listed right after it

    def test_one_level_only(self):
        self.save(self.maint, parent=self.ops.pk)
        self.save(self.quality, parent=self.maint.pk)   # under one that is itself under another
        self.assertIsNone(self.quality.parent)
        self.save(self.ops, parent=self.quality.pk)     # has a department under it
        self.assertIsNone(self.ops.parent)
        self.save(self.ops, parent=self.ops.pk)         # under itself
        self.assertIsNone(self.ops.parent)

    def test_the_bigger_department_includes_its_jobs(self):
        Department.objects.filter(pk=self.maint.pk).update(parent=self.ops)
        Role.objects.create(code="tech", name="فني صيانة", department=self.maint)
        forget_roles()
        self.assertEqual(set(department_jobs(f"dept:{self.ops.pk}")), {"branch_manager", "tech"})
        self.assertEqual(department_jobs(f"dept:{self.maint.pk}"), ["tech"])
        self.assertEqual(own_jobs(self.ops.pk), ["branch_manager"])
        html = self.client.get(reverse("org"), {"dept": self.ops.pk})
        self.assertEqual({n["role"].code for n in html.context["tree"]}, {"branch_manager", "tech"})

    def test_its_boards_link_to_each_other(self):
        self.save(self.maint, parent=self.ops.pk)
        board = lambda d: reverse("department_board", args=[d.pk])  # noqa: E731
        self.assertContains(self.client.get(board(self.ops)), f'{board(self.maint)}?p=month">')
        self.assertContains(self.client.get(board(self.maint)), f'{board(self.ops)}?p=month">إدارة التشغيل')

    def test_deleting_the_bigger_one_keeps_it(self):
        self.save(self.maint, parent=self.ops.pk)
        self.client.post(reverse("department_delete", args=[self.ops.pk]))
        self.maint.refresh_from_db()
        self.assertIsNone(self.maint.parent)


class FollowersTests(_Answers):

    def test_the_operations_manager_still_follows_a_job_moved_under_operations(self):
        """The factory's manager moves to «الإنتاج»: the sector manager above keeps following only when it is under
        «التشغيل»."""
        ops = Department.objects.get(name="التشغيل")
        making = Department.objects.create(name="الإنتاج")
        boss = Role.objects.create(code="boss", name="مدير القطاع", department=ops, caps=["report.quality.view"],
                                   parent=Role.objects.get(code="admin"))
        Role.objects.filter(code="branch_manager").update(parent=boss, department=making)
        forget_roles()
        sector = self.user("sector", "boss", [self.branch])
        self.assertNotIn(sector, workflow.followers(self.branch)[0])
        making.parent = ops
        making.save()
        self.assertIn(sector, workflow.followers(self.branch)[0])


class ItemsOfADepartmentUnderTests(_Answers):

    def setUp(self):
        super().setUp()
        self.big = Department.objects.create(name="الخدمات")
        self.maint.parent = self.big
        self.maint.save()
        Role.objects.create(code="head", name="مدير الخدمات", department=self.big,
                            caps=["dept_items.view", "dept_items.edit"], parent=Role.objects.get(code="admin"))
        forget_roles()
        self.head = self.user("head1", "head", [self.branch])

    def put_on_maintenance(self):
        self.to_maintenance()
        self.review("accept")
        self.assertEqual(self.a.dept, self.maint)

    def part(self, who):
        self.client.force_login(who)
        return self.client.get(reverse("approvals")).context["dept"]

    def answer(self, who):
        self.client.force_login(who)
        r = self.client.post(reverse("dept_item_answer", args=[self.a.pk]), {"reply": "اتصلحت"})
        self.reload()
        return r

    def test_its_people_answer_and_the_bigger_ones_only_see(self):
        self.put_on_maintenance()
        self.assertEqual(causes.dept_people(self.maint, self.branch), [self.tech])
        self.assertEqual(len(self.part(self.tech)["mine"]), 1)
        above = self.part(self.head)
        self.assertEqual(above["mine"], [])
        self.assertEqual([r["a"].pk for r in above["list"]["rows"]], [self.a.pk])
        self.assertEqual(above["numbers"]["waiting"], 1)
        self.assertEqual([d.name for d in above["list"]["choices"]], ["الخدمات", "الصيانة"])
        self.assertEqual(self.answer(self.head).status_code, 403)
        self.answer(self.tech)
        self.assertEqual(self.a.dept_reply, "اتصلحت")

    def test_its_people_dont_see_the_bigger_ones_items(self):
        self.to_maintenance(picked_dept=self.big.pk)
        self.review("accept")
        self.assertEqual(self.part(self.tech)["list"]["rows"], [])
        self.assertEqual(len(self.part(self.head)["mine"]), 1)
        self.assertEqual(causes.dept_people(self.big, self.branch), [self.head])
        # and asking for the bigger one in the address changes nothing
        self.client.force_login(self.tech)
        page = self.client.get(reverse("approvals"), {"dept": self.big.pk})
        self.assertEqual(page.context["dept"]["list"]["rows"], [])

    def test_with_no_jobs_yet_the_bigger_one_answers(self):
        Role.objects.filter(code="tech").update(department=None)
        forget_roles()
        self.put_on_maintenance()
        self.assertEqual(causes.dept_people(self.maint, self.branch), [self.head])
        self.assertEqual(len(self.part(self.head)["mine"]), 1)
        self.answer(self.head)
        self.assertEqual(self.a.dept_reply, "اتصلحت")


class CostLineTests(LoggedIn):

    def setUp(self):
        self.care = Department.objects.get(name="إرضاء العملاء")

    def test_customer_care_is_marked_and_still_takes_complaints(self):
        self.assertTrue(self.care.cost_only)
        self.assertTrue(self.care.takes_complaints)
        self.assertIn(self.care, self.client.get(reverse("complaints")).context["depts"])

    def test_it_is_offered_nowhere_work_is_sent_to(self):
        pol = workflow.policy("quality")
        pol.dept_choice, pol.choice_depts = True, []
        self.assertNotIn(self.care, causes.choice_departments(pol))
        pol.choice_depts = [self.care.pk]   # chosen before it was marked
        self.assertNotIn(self.care, causes.choice_departments(pol))
        self.assertNotIn(f"dept:{self.care.pk}", dict(department_choices()))
        self.assertEqual(expand_jobs([f"dept:{self.care.pk}"]), [])
        for page in ("job_new", "cause_types", "setup", "users"):
            self.assertNotContains(self.client.get(reverse(page)), f'<option value="{self.care.pk}">📥 إرضاء')
        self.assertNotIn(str(self.care.pk),
                         dict(self.client.get(reverse("job_new")).context["form"].fields["department"].choices))

    def test_an_item_whose_cause_belongs_to_it_goes_nowhere(self):
        pol = workflow.policy("quality")
        pol.dept_routing = pol.cause_types = True
        kind = CauseType.objects.create(name="ترضية", department=self.care)
        a = type("Action", (), {"mode": "action", "cause_type_id": kind.pk, "cause_type": kind})()
        self.assertIsNone(causes.goes_to(a, pol))

    def test_the_switch_is_on_its_page(self):
        self.client.post(reverse("department_edit", args=[self.care.pk]), _form(self.care, takes_complaints="on"))
        self.care.refresh_from_db()
        self.assertFalse(self.care.cost_only)
        self.assertIn(f"dept:{self.care.pk}", dict(department_choices()))

    def test_a_department_with_jobs_cant_become_one(self):
        quality = Department.objects.get(name="الجودة")
        r = self.client.post(reverse("department_edit", args=[quality.pk]), _form(quality, cost_only="on"))
        self.assertContains(r, "انقلهم الأول")
        quality.refresh_from_db()
        self.assertFalse(quality.cost_only)
