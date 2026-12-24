"""Who may change a complaint they can only see, and what other branches' complaints give away."""
import io

from django.contrib.auth.models import User
from django.urls import reverse
from openpyxl import Workbook, load_workbook

from ..complaints import followup
from ..excel import add_row
from ..models import Branch, Complaint, Department, Profile, Role
from ..permissions import forget_roles
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class ComplaintRightsTests(LoggedIn):
    def setUp(self):
        self.mine = Branch.objects.create(name="البحر")
        self.other = Branch.objects.create(name="الشروق")
        self.safety = self.complaint(self.other, safety=True)
        self.addCleanup(forget_roles)

    def complaint(self, branch, **more):
        return Complaint.objects.create(branch=branch, phone="01000000055", customer="عميل", type="نقص عدد",
                                        details="تفاصيل", date="2026-12-01", **more)

    def person(self, name, caps, role="viewer"):
        u = User.objects.create_user(name, password="x", first_name=name)
        Profile.objects.create(user=u, role=role, caps=caps).branches.set([self.mine])
        self.client.force_login(u)
        return u

    def test_seeing_for_food_safety_does_not_allow_changing(self):
        self.person("s", ["complaint.view", "complaint.edit", "complaint.delete", "complaint_feedback.edit",
                          "complaint_safety.edit"])
        page = reverse("complaint_detail", args=[self.safety.pk])
        self.assertEqual(self.client.get(page).status_code, 200)
        self.assertEqual(self.client.get(reverse("complaint_edit", args=[self.safety.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("complaint_delete", args=[self.safety.pk])).status_code, 403)
        self.assertEqual(self.client.post(page, {"step": "feedback", "feedback": "x"}).status_code, 403)
        own = self.complaint(self.mine)
        self.assertEqual(self.client.get(reverse("complaint_edit", args=[own.pk])).status_code, 200)

    def test_other_branches_stay_out_of_the_history_and_the_phone_lookup(self):
        self.person("c", ["complaint.view", "complaint.edit", "complaint_phone.view"])
        own = self.complaint(self.mine)
        page = self.client.get(reverse("complaint_detail", args=[own.pk]))
        self.assertEqual(page.context["history"], [])
        got = self.client.get(reverse("complaint_lookup"), {"phone": "01000000055"}).json()
        self.assertEqual(got["count"], 1)
        self.assertEqual(got["branch"], self.mine.pk)

    def test_only_one_supervisor_takes_a_food_safety_complaint(self):
        a, b = self.person("a", []), self.person("b", [])
        stale = Complaint.objects.get(pk=self.safety.pk)
        from django.utils import timezone
        self.assertTrue(followup._take(self.safety, a, timezone.now()))
        self.assertFalse(followup._take(stale, b, timezone.now()))
        self.safety.refresh_from_db()
        self.assertEqual(self.safety.safety_by, a)

    def test_settings_editor_does_not_give_their_own_job_the_complaints(self):
        Role.objects.create(code="t_set", name="إعدادات")
        forget_roles()
        dept = Department.objects.create(name="المخازن", takes_complaints=True)
        self.person("e", ["complaint_data.view", "complaint_data.edit"], role="t_set")
        self.client.post(reverse("complaint_settings"),
                         {"tab": "depts", "what": "dept", "action": "save", "pk": dept.pk, "roles": ["t_set"]})
        dept.refresh_from_db()
        self.assertNotIn("t_set", dept.complaint_roles or [])

    def test_delete_permission_does_not_save_settings(self):
        dept = Department.objects.create(name="المخازن", takes_complaints=True)
        self.person("d", ["complaint_data.view", "complaint_data.delete"])
        r = self.client.post(reverse("complaint_settings"),
                             {"what": "dept", "action": "delete", "pk": dept.pk, "roles": ["viewer"]})
        self.assertEqual(r.status_code, 403)


class ExcelRowTests(LoggedIn):
    def test_formula_is_text_and_control_characters_are_dropped(self):
        wb = Workbook()
        add_row(wb.active, ["=1+1", "قبل\x0bبعد"])
        out = io.BytesIO()
        wb.save(out)
        cells = load_workbook(io.BytesIO(out.getvalue())).active[1]
        self.assertEqual([c.data_type for c in cells], ["s", "s"])
        self.assertEqual(cells[1].value, "قبلبعد")

    def test_complaints_file_never_holds_a_formula(self):
        b = Branch.objects.create(name="البحر")
        Complaint.objects.create(branch=b, phone="01000000055", customer="=HYPERLINK(1)", type="نقص عدد",
                                 details="x", date="2026-12-01")
        r = self.client.get(reverse("complaints"), {"export": "xlsx", "from": "2026-12-01", "to": "2026-12-02"})
        cells = [c for row in load_workbook(io.BytesIO(r.content)).active.iter_rows() for c in row]
        self.assertEqual([c for c in cells if c.data_type == "f"], [])
