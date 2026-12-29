"""quality/causes/reach.py: a department's item reaches whoever follows its branch, or the whole department when nobody
in it follows that branch (the warehouse has no sales branches); nothing else of the branch opens for them."""
from django.urls import reverse

from ..models import Branch, CorrectiveAction, Evaluation, Profile
from ..permissions import allowed_branches
from .helpers import setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)
from .test_causes import _Causes


class DepartmentReachTests(_Causes):

    def setUp(self):
        super().setUp()
        self.store = Branch.objects.create(name="المخزن", type="store")
        self.follow(self.tech, self.store)   # the department's only person doesn't follow the item's branch

    def follow(self, user, *branches):
        Profile.objects.get(user=user).branches.set(branches)

    def sent_item(self):
        """An item of «البستان» sent to the maintenance department."""
        e = self.approved()
        self.write(e, self.repair, preventive="")
        return e.actions.get()

    def page(self, user):
        self.client.force_login(user)
        return self.client.get(reverse("approvals")).content.decode()

    def answer(self, user, item):
        self.client.force_login(user)
        status = self.client.post(reverse("dept_item_answer", args=[item.pk]), {"reply": "اتصلحت"}).status_code
        return status, CorrectiveAction.objects.get(pk=item.pk).dept_reply

    def test_nobody_follows_the_branch_so_the_department_hears_sees_and_answers(self):
        item = self.sent_item()
        self.assertTrue(any("📥" in n for n in self.notes(self.tech)))
        self.assertIn("نظافة الثلاجة", self.page(self.tech))
        self.assertEqual(self.answer(self.tech, item), (302, "اتصلحت"))

    def test_the_rest_of_the_branch_stays_closed(self):
        item = self.sent_item()
        self.assertNotIn(self.branch, allowed_branches(self.tech))
        self.assertNotIn(reverse("detail", args=[item.evaluation_id]), self.page(self.tech))
        self.assertNotEqual(self.client.get(reverse("detail", args=[item.evaluation_id])).status_code, 200)

    def test_when_someone_follows_the_branch_only_they_get_it(self):
        near = self.user("near", "tech", [self.branch])
        item = self.sent_item()
        self.assertTrue(any("📥" in n for n in self.notes(near)))
        self.assertFalse(any("📥" in n for n in self.notes(self.tech)))
        self.assertNotIn("نظافة الثلاجة", self.page(self.tech))
        self.assertEqual(self.answer(self.tech, item), (403, ""))
        self.assertEqual(self.answer(near, item), (302, "اتصلحت"))

    def test_another_department_doesnt_get_it(self):
        item = self.sent_item()
        self.follow(self.bm, self.store)   # operations: the sector manager follows every branch
        self.assertEqual(self.answer(self.bm, item)[0], 403)
        self.assertEqual(Evaluation.objects.count(), 1)
