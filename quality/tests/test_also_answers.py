"""«بيرد كمان على بنود»: a job that answers another department's items besides its own (Role.also_answers), as the
head chef who is in التشغيل and answers الإنتاج too. Chosen on the job's page."""
from django.urls import reverse

from .. import causes
from ..causes.inbox_page import answers_for
from ..models import Branch, Department, Profile, Role
from ..permissions import forget_roles
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)
from .test_capa_answers import _Answers

ITEM_CAPS = ["dept_items.view", "dept_items.edit"]


class AlsoAnswersTests(_Answers):

    def setUp(self):
        super().setUp()
        self.kitchen = Department.objects.create(name="المطابخ")
        self.job = Role.objects.create(code="chef", name="شيف", department=self.kitchen, caps=ITEM_CAPS,
                                       parent=Role.objects.get(code="admin"))
        forget_roles()
        self.chef = self.user("chef1", "chef", [self.branch])

    def also(self, *depts):
        self.job.also_answers = [d.pk for d in depts]
        self.job.save()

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

    def test_the_setting_opens_the_items_and_the_answer(self):
        self.put_on_maintenance()
        self.assertEqual(self.part(self.chef)["list"]["rows"], [])
        self.assertEqual(self.answer(self.chef).status_code, 403)
        self.also(self.maint)
        self.assertEqual(len(self.part(self.chef)["mine"]), 1)
        self.answer(self.chef)
        self.assertEqual(self.a.dept_reply, "اتصلحت")

    def test_its_people_are_told_with_the_departments_people(self):
        self.also(self.maint)
        self.put_on_maintenance()
        self.assertEqual(causes.dept_people(self.maint, self.branch), [self.tech, self.chef])
        self.assertTrue(any("📥" in n for n in self.notes(self.chef)))

    def test_it_takes_nothing_from_the_departments_people(self):
        """The department's person follows another branch only: they still get the item, though the chef follows it."""
        store = Branch.objects.create(name="المخزن", type="store")
        Profile.objects.get(user=self.tech).branches.set([store])
        self.also(self.maint)
        self.put_on_maintenance()
        self.assertEqual(causes.dept_people(self.maint, self.branch), [self.tech, self.chef])
        self.assertEqual(len(self.part(self.tech)["mine"]), 1)

    def test_only_in_its_own_branches(self):
        store = Branch.objects.create(name="المخزن", type="store")
        Profile.objects.get(user=self.chef).branches.set([store])
        self.also(self.maint)
        self.put_on_maintenance()
        self.assertEqual(causes.dept_people(self.maint, self.branch), [self.tech])
        self.assertEqual(self.part(self.chef)["mine"], [])
        self.assertEqual(self.answer(self.chef).status_code, 403)

    def test_a_job_in_no_department_can_have_it_too(self):
        self.job.department = None
        self.also(self.maint)
        self.put_on_maintenance()
        self.assertEqual(len(self.part(self.chef)["mine"]), 1)

    def test_claims_stay_with_the_department(self):
        self.also(self.maint)
        self.assertEqual(answers_for(self.chef), {self.kitchen.pk})


class JobPageTests(LoggedIn):

    def setUp(self):
        self.ops = Department.objects.get(name="التشغيل")
        self.making = Department.objects.create(name="الإنتاج", parent=self.ops)
        self.job = Role.objects.create(code="chef", name="شيف", department=self.ops, caps=ITEM_CAPS,
                                       parent=Role.objects.get(code="admin"))
        forget_roles()
        self.url = reverse("job_edit", args=[self.job.pk])

    def save(self, **data):
        self.client.post(self.url, {"name": "شيف", "parent": self.job.parent_id, "department": self.ops.pk,
                                    "caps": ITEM_CAPS, **data})
        self.job.refresh_from_db()
        return self.job.also_answers

    def test_chosen_and_cleared_on_the_page(self):
        self.assertEqual(self.save(also_sent=1, also_answers=[self.making.pk]), [self.making.pk])
        self.assertContains(self.client.get(self.url), f'name="also_answers" value="{self.making.pk}" checked')
        self.assertEqual(self.save(also_sent=1), [])

    def test_its_own_department_isnt_kept(self):
        self.assertEqual(self.save(also_sent=1, also_answers=[self.ops.pk, self.making.pk]), [self.making.pk])

    def test_a_page_without_the_choice_changes_nothing(self):
        self.save(also_sent=1, also_answers=[self.making.pk])
        self.assertEqual(self.save(), [self.making.pk])

    def test_a_manager_gives_only_departments_they_cover(self):
        """Whoever edits jobs without being the system admin can't open another department's items."""
        quality = Department.objects.get(name="الجودة")
        boss = Role.objects.create(code="boss", name="مدير القطاع", department=self.ops, parent=self.job.parent,
                                   caps=["jobs.view", "jobs.edit", *ITEM_CAPS])
        Role.objects.create(code="maker", name="مدير إنتاج", department=self.making, parent=boss)
        self.job.parent = boss
        self.job.save()
        forget_roles()
        from django.contrib.auth.models import User
        user = User.objects.create_user("boss1", password="x")
        Profile.objects.update_or_create(user=user, defaults={"role": "boss"})
        self.client.force_login(user)
        self.assertEqual(self.save(also_sent=1, also_answers=[quality.pk]), [])
        self.assertEqual(self.save(also_sent=1, also_answers=[self.making.pk]), [self.making.pk])
