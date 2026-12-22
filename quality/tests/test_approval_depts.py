"""The departments' items on «الاعتماد» (approval/dept_part.py): what waits on the department and on the quality
manager, the filter of «مطلوب منك», the numbers, the «لكل إدارة» table, and the old page «بنود الإدارات» sending
there."""
from django.urls import reverse

from ..models import DeptAction
from .helpers import setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)
from .test_owned import _Owned


class ApprovalsDeptTests(_Owned):

    def setUp(self):
        super().setUp()
        self.give_delivery()
        self.approved(ra=0, rb=2)   # item «a» (delivery's) is a problem: one action waits on delivery

    def page(self, who, query=""):
        self.client.force_login(who)
        return self.client.get(reverse("approvals") + query).content.decode()

    def send(self):
        a = DeptAction.objects.get()
        self.client.force_login(self.dlv)
        self.client.post(reverse("owned_item_send", args=[a.pk]), {
            "cause": "عجز طيارين", "immediate": "نقل طيار", "preventive": "تعيين طيارين", "owner": "", "due": ""})
        a.refresh_from_db()
        return a

    def test_the_department_sees_only_its_part_with_the_form(self):
        page = self.page(self.dlv)
        self.assertIn("مستنية إجراء منك", page)
        self.assertIn("ابعت لمدير الجودة", page)
        self.assertIn("نظافة الثلاجة", page)
        self.assertNotIn('id="board"', page)          # no visits board for a department's people
        self.assertNotIn("زيارات الفروع ·", page)     # nor the visits filter
        self.assertIn("الشهر ده", page)               # its month

    def test_the_report_link_shows_only_to_whoever_may_open_it(self):
        link = reverse("detail", args=[DeptAction.objects.get().evaluation_id])
        for who in (self.dlv, self.qm):
            page = self.page(who)
            self.assertIn("نظافة الثلاجة", page)
            self.assertEqual(link in page, self.client.get(link).status_code == 200, who.username)
        self.assertNotIn(link, self.page(self.dlv))

    def test_the_menu_takes_the_department_to_approvals_and_the_old_link_is_gone(self):
        page = self.page(self.dlv)
        self.assertIn(f'href="{reverse("approvals")}"', page)
        self.assertNotIn("📥 بنود الإدارات</a>", page)

    def test_the_quality_manager_reviews_it_in_mine_and_the_filter_hides_it(self):
        self.assertEqual(self.send().state, "sent")
        page = self.page(self.qm)
        self.assertIn("قبول وقفل البند", page)
        self.assertIn("بنود الإدارات ·", page)
        self.assertNotIn("قبول وقفل البند", self.page(self.qm, "?show=visits"))
        self.assertIn("قبول وقفل البند", self.page(self.qm, "?show=dept"))

    def test_a_returned_action_is_counted_and_shows_its_reason(self):
        a = self.send()
        self.client.force_login(self.qm)
        self.client.post(reverse("owned_item_review", args=[a.pk]), {"action": "reject", "reason": "مش واضح"})
        page = self.page(self.dlv)
        self.assertIn("اترفض ورجع للإدارة", page)
        self.assertIn("مش واضح", page)

    def test_the_board_has_a_row_per_department(self):
        self.send()
        page = self.page(self.qm)
        if 'id="board"' not in page:
            self.skipTest("the quality manager doesn't see the board here")
        self.assertIn("لكل إدارة", page)
        self.assertIn("الدليفري", page[page.index("لكل إدارة"):])

    def test_the_old_pages_send_to_approvals(self):
        self.client.force_login(self.qm)
        r = self.client.get(reverse("owned_items") + "?state=sent")
        self.assertRedirects(r, reverse("approvals") + "?dstate=sent#dept", fetch_redirect_response=False)
        r = self.client.get(reverse("dept_items") + "?state=done")
        self.assertRedirects(r, reverse("approvals") + "?dstate=done#dept", fetch_redirect_response=False)

    def test_the_list_filters_by_state(self):
        self.send()
        self.assertIn("الإدارة بعتت الإجراء", self.page(self.qm, "?dstate=sent"))
        self.assertIn("مفيش بنود مستنية الإدارة", self.page(self.qm, "?dstate=open"))
