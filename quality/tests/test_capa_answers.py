"""«هترد إزاي على البند ده؟»: the three answers to a problem item: a corrective action, «المشكلة تبع إدارة تانية» with its
reasons, or an objection to the rating with photos; their review, and the settings that change them."""
from django.urls import reverse

from .. import causes, workflow
from ..models import ApprovalPolicy, CauseType, CorrectiveAction, Department, Role
from ..permissions import forget_roles
from .helpers import ApprovalSetup, _jpeg, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class _Answers(ApprovalSetup):
    """An approved visit with one problem, and a maintenance department with one person."""

    def setUp(self):
        super().setUp()
        self.maint = Department.objects.create(name="الصيانة")
        Role.objects.create(code="tech", name="فني صيانة", department=self.maint,
                            caps=["dept_items.view", "dept_items.edit"], parent=Role.objects.get(code="admin"))
        forget_roles()
        self.tech = self.user("tech1", "tech", [self.branch])
        self.save_visit()
        self.e = self.visit()
        self.approve(self.e)
        self.a = self.e.actions.get()

    def set_policy(self, **values):
        workflow.policy("quality")
        ApprovalPolicy.objects.filter(kind="quality").update(**values)

    def reload(self):
        self.e.refresh_from_db()
        self.a = CorrectiveAction.objects.get(pk=self.a.pk)

    def send(self, answer, action="submit", who=None, **fields):
        """The branch manager's answer; the field names get the item's number."""
        self.client.force_login(who or self.bm)
        data = {f"{k}_{self.a.pk}": v for k, v in fields.items()}
        r = self.client.post(reverse("capa", args=[self.e.pk]), {"action": action, f"answer_{self.a.pk}": answer, **data})
        self.reload()
        return r

    def to_maintenance(self, **fields):
        return self.send("dept", **{"picked_dept": self.maint.pk, "dept_reason": "بلّغناهم من أسبوع", **fields})

    def review(self, action, **fields):
        self.client.force_login(self.qm)
        data = {f"{k}_{self.a.pk}": v for k, v in fields.items()}
        self.client.post(reverse("capa", args=[self.e.pk]), {"action": action, **data})
        self.reload()

    def page(self, who=None):
        self.client.force_login(who or self.bm)
        return self.client.get(reverse("capa", args=[self.e.pk])).content.decode()

    def asked(self):
        return [n for n in self.notes(self.tech) if "📥" in n]


class ThreeAnswersTests(_Answers):

    def test_the_page_offers_the_three_and_one_must_be_picked(self):
        html = self.page()
        for value in ("action", "dept", "dispute"):
            self.assertIn(f'name="answer_{self.a.pk}" value="{value}"', html)
        self.send("")
        self.assertEqual(self.e.status, "capa")
        self.assertIn("اختار هترد إزاي", self.page())

    def test_an_action_drops_what_was_written_for_a_department(self):
        self.to_maintenance(action="save")
        self.assertEqual(self.a.mode, "dept")
        self.send("action", cause="مفيش جدول", immediate="اتنضفت", preventive="جدول يومي", owner="الشيف",
                  due=self.date.isoformat())
        self.assertEqual((self.e.status, self.a.mode), ("capa_review", "action"))
        self.assertEqual((self.a.picked_dept, self.a.dept_reason), (None, ""))

    def test_picking_another_answer_takes_the_objection_back(self):
        self.send("dispute", action="save", dispute_reason="الصورة قديمة")
        self.assertEqual(self.a.mode, "dispute")
        self.to_maintenance(action="save")
        self.assertEqual((self.a.mode, self.a.dispute), ("dept", ""))


class DepartmentAnswerTests(_Answers):

    def test_it_needs_the_department_and_the_reasons(self):
        self.send("dept", picked_dept="", dept_reason="")
        self.assertEqual(self.e.status, "capa")
        self.assertEqual(self.a.missing(), ["الإدارة المسؤولة", "أسباب إنها تخص الإدارة"])

    def test_no_photo_or_action_is_asked_for(self):
        self.set_policy(capa_photo=True)
        self.to_maintenance()
        self.assertEqual(self.e.status, "capa_review")

    def test_it_reaches_the_department_only_after_the_review_accepts_it(self):
        self.to_maintenance()
        self.assertIsNone(self.a.dept)
        self.assertEqual(self.asked(), [])
        self.assertIn("بلّغناهم من أسبوع", self.page(self.qm))
        self.review("accept")
        self.assertEqual((self.e.status, self.a.dept), ("closed", self.maint))
        self.assertEqual(len(self.asked()), 1)
        self.assertIn("بلّغناهم من أسبوع", self.asked()[0])
        # the department sees the reasons and answers
        self.client.force_login(self.tech)
        self.assertIn("بلّغناهم من أسبوع", self.client.get(reverse("approvals")).content.decode())
        self.client.post(reverse("dept_item_answer", args=[self.a.pk]), {"reply": "اتغيّر الكمبروسر"})
        self.reload()
        self.assertEqual(self.a.dept_reply, "اتغيّر الكمبروسر")

    def test_rejected_it_returns_to_the_branch_and_the_department_isnt_told(self):
        self.to_maintenance()
        self.review("reject", bad="1", why="النظافة مسؤولية الفرع")
        self.assertEqual((self.e.status, self.a.dept), ("capa_returned", None))
        self.assertEqual(self.asked(), [])
        self.assertIn("النظافة مسؤولية الفرع", self.page())

    def test_operations_review_it_first_when_their_step_is_on(self):
        self.set_policy(ops_review=True)
        self.to_maintenance()
        self.assertEqual(self.e.status, "capa_ops")

    def test_without_a_review_step_it_goes_when_the_visit_closes(self):
        self.set_policy(capa_review=False)
        self.to_maintenance()
        self.assertEqual((self.e.status, self.a.dept), ("closed", self.maint))

    def test_a_draft_never_sent_doesnt_reach_the_department(self):
        self.to_maintenance(action="save")
        self.e.capa_missed = True
        workflow.close(self.e, None)
        self.reload()
        self.assertIsNone(self.a.dept)

    def test_setting_to_send_it_right_away(self):
        self.set_policy(dept_after_review=False)
        self.to_maintenance()
        self.assertEqual((self.e.status, self.a.dept), ("capa_review", self.maint))
        self.review("accept")
        self.assertEqual(len(self.asked()), 1)   # not told again on closing

    def test_another_department_than_the_one_its_cause_type_was_sent_to(self):
        """The cause type sent it to one department; after a rejection the branch picks another."""
        other = Department.objects.create(name="المخازن")
        kind = CauseType.objects.create(name="نقص خامات", department=other)
        self.send("action", cause_type=kind.pk, cause="نقص", immediate="اتطلب", owner="الشيف", due=self.date.isoformat())
        self.assertEqual(self.a.dept, other)
        self.review("reject", bad="1", why="مش المخازن")
        self.to_maintenance()
        self.assertIsNone(self.a.dept)
        self.review("accept")
        self.assertEqual(self.a.dept, self.maint)

    def test_switched_off_the_choice_isnt_offered(self):
        self.set_policy(dept_choice=False)
        self.assertNotIn('value="dept"', self.page())
        self.to_maintenance()
        self.assertEqual(self.e.status, "capa")

    def test_the_settings_choose_which_departments_are_offered(self):
        other = Department.objects.create(name="المخازن")
        self.client.force_login(self.admin())
        page = reverse("approval_settings")
        r = self.client.get(page)
        data = {k: v for k, v in r.context["form"].initial.items() if v not in (None, False)}
        data = {k: ("on" if v is True else v) for k, v in data.items()}
        self.client.post(page, {**data, "routing": "1", "report": "quality", "choice_depts": [other.pk]})
        pol = workflow.policy("quality")
        self.assertEqual(pol.choice_depts, [other.pk])
        self.assertEqual(causes.choice_departments(pol), [other])
        self.to_maintenance()                 # not one of them any more
        self.assertIsNone(self.a.picked_dept)

    def admin(self):
        from django.contrib.auth.models import User
        return User.objects.create_superuser("root", "", "x")


class ObjectionPhotoTests(_Answers):

    def test_an_objection_with_a_photo_is_shown_to_the_reviewer(self):
        self.send("dispute", dispute_reason="الثلاجة كانت في الصيانة", dphoto=_jpeg())
        self.assertEqual((self.e.status, self.a.dispute), ("capa_review", "open"))
        self.assertEqual((len(self.a.dispute_photos), len(self.a.fix_photos)), (1, 0))
        self.assertIn(self.a.dispute_photos[0].image.url, self.page(self.qm))

    def test_the_photo_isnt_required(self):
        self.send("dispute", dispute_reason="الثلاجة كانت في الصيانة")
        self.assertEqual(self.e.status, "capa_review")

    def test_a_photo_goes_up_alone_and_can_be_taken_away(self):
        self.client.force_login(self.bm)
        url = reverse("capa_photo_add", args=[self.e.pk, self.a.pk])
        photo = self.client.post(url, {"photo": _jpeg(), "kind": "dispute"}).json()["photo"]
        self.assertEqual(len(self.a.dispute_photos), 1)
        self.send("dispute", action="save", del_dphoto=photo["id"])
        self.assertEqual(self.a.dispute_photos, [])

    def test_an_answer_saved_while_the_photo_goes_up_is_kept(self):
        from ..approval.capa_item import touch_only
        old = CorrectiveAction.objects.get(pk=self.a.pk)      # read when the upload started
        self.send("dispute", action="save", dispute_reason="الثلاجة كانت في الصيانة")
        touch_only(old, self.bm)
        self.reload()
        self.assertEqual((self.a.mode, self.a.dispute_reason), ("dispute", "الثلاجة كانت في الصيانة"))

    def test_it_doesnt_count_as_the_photo_after_the_fix(self):
        self.set_policy(capa_photo=True)
        self.send("dispute", action="save", dispute_reason="س", dphoto=_jpeg())
        self.send("action", cause="س", immediate="ف", preventive="و", owner="م", due=self.date.isoformat())
        self.assertEqual(self.a.missing(need_photo=True), ["صورة بعد التصحيح"])

    def test_whoever_cant_object_cant_add_its_photo(self):
        self.client.force_login(self.ops)     # steps in for the branch manager, without «يعترض»
        r = self.client.post(reverse("capa_photo_add", args=[self.e.pk, self.a.pk]), {"photo": _jpeg(), "kind": "dispute"})
        self.assertEqual(r.status_code, 403)

    def test_once_rejected_only_the_other_two_answers_are_left(self):
        self.send("dispute", dispute_reason="الثلاجة كانت في الصيانة")
        self.review("reject", dispute_ok="0", dispute_reply="الصورة واضحة")
        self.assertEqual((self.e.status, self.a.mode), ("capa_returned", ""))
        html = self.page()
        self.assertNotIn('value="dispute"', html)
        self.assertIn('value="dept"', html)
        self.to_maintenance()
        self.assertEqual(self.e.status, "capa_review")
