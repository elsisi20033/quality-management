"""The customer's number on complaints: stars for whoever lacks «complaint_phone.view», on the pages, the Excel file,
the WhatsApp message and the API; searching by number; and that ticking the box shows it (complaints/phone.py)."""
import io

from django.contrib.auth.models import User
from django.urls import reverse

from ..models import Branch, Complaint, Profile, Role
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

PHONE = "01000000055"
STARS = "***********"


class ComplaintPhoneTests(LoggedIn):

    def setUp(self):
        self.bahr = Branch.objects.create(name="البحر")
        data = {"phone": PHONE, "customer": "علا", "branch": self.bahr.pk, "channel": "Hotline",
                "order_time": "23:39", "complaint_time": "00:45", "type": "نقص عدد", "cause": "خطأ موظف فرع",
                "responsible": "الفرع - تعبئة", "details": "ناقص بطاطس", "action": "إرسال النواقص",
                "reply": "تقبل الاعتذار", "compensated": "0"}
        self.client.post(reverse("complaint_new"), data)   # as the system admin
        self.client.post(reverse("complaint_new"), {**data, "details": "تاني مرة"})
        self.c = Complaint.objects.order_by("id").first()
        self.assertEqual(Complaint.objects.filter(phone=PHONE).count(), 2)
        self.viewer = self.user("v", "viewer")            # «الإدارة (عرض فقط)»: sees complaints, not numbers
        self.bm = self.user("bm", "branch_manager", [self.bahr])

    def user(self, name, role, branches=()):
        u = User.objects.create_user(name, password="x", first_name=name)
        Profile.objects.create(user=u, role=role).branches.set(branches)
        return u

    def page(self, who, name, *args, query=""):
        self.client.force_login(who)
        r = self.client.get(reverse(name, args=args) + query)
        self.assertEqual(r.status_code, 200)
        return r.content.decode()

    def test_starting_jobs(self):
        from ..permissions import can
        for code in ("cs_manager", "cs_supervisor", "cs_feedback", "branch_manager", "delivery_manager"):
            self.assertIn("complaint_phone.view", Role.objects.get(code=code).caps, code)
        for code in ("viewer", "quality_manager", "inspector", "delivery_supervisor"):
            self.assertNotIn("complaint_phone.view", Role.objects.get(code=code).caps, code)
        self.assertTrue(can(self.admin_user, "complaint_phone.view"))

    def test_pages_show_stars(self):
        for name, args in (("complaint_detail", [self.c.pk]), ("complaints", []), ("complaint_dashboard", [])):
            html = self.page(self.viewer, name, *args)
            self.assertNotIn(PHONE, html, name)
            self.assertIn(STARS, html, name)
            html = self.page(self.bm, name, *args)
            self.assertIn(PHONE, html, name)
        # the page right after recording (its WhatsApp message) too
        self.assertNotIn(PHONE, self.page(self.viewer, "complaint_detail", self.c.pk, query="?new=1"))

    def test_repeat_customer_link(self):
        """«اشتكوا أكتر من مرة» links to the customer's complaints without the number in the address."""
        html = self.page(self.viewer, "complaint_dashboard")
        self.assertIn("same=", html)
        last = Complaint.objects.order_by("-id").first()
        html = self.page(self.viewer, "complaints", query=f"?same={last.pk}")
        for c in Complaint.objects.all():
            self.assertIn(reverse("complaint_detail", args=[c.pk]), html)

    def test_search_by_number(self):
        row = reverse("complaint_detail", args=[self.c.pk])
        self.assertIn(row, self.page(self.viewer, "complaints", query=f"?q={PHONE}"))
        self.assertNotIn(row, self.page(self.viewer, "complaints", query="?q=0100000"))   # a part: no
        self.assertIn(row, self.page(self.bm, "complaints", query="?q=0100000"))

    def test_excel(self):
        from openpyxl import load_workbook
        for who, seen in ((self.viewer, False), (self.bm, True)):
            self.client.force_login(who)
            r = self.client.get(reverse("complaints") + "?export=xlsx")
            ws = load_workbook(io.BytesIO(r.content)).active
            col = [c.value for c in ws[1]].index("رقم العميل")
            self.assertEqual(ws.cell(row=2, column=col + 1).value, PHONE if seen else STARS)

    def test_excel_needs_the_export_permission(self):
        """The button is hidden without «تصدير», and typing the address is refused too."""
        from ..permissions import forget_roles
        role = Role.objects.get(code="viewer")
        role.caps = [c for c in role.caps if c != "export.view"]
        role.save()
        forget_roles()
        self.assertNotIn("export=xlsx", self.page(self.viewer, "complaints"))
        self.assertEqual(self.client.get(reverse("complaints") + "?export=xlsx").status_code, 403)

    def test_api(self):
        from .. import api_more
        from ..permissions import allowed_branches
        one = api_more.data_complaint(allowed_branches(self.viewer), self.c.pk, None, user=self.viewer)
        self.assertEqual(one["phone"], STARS)
        self.assertNotIn(PHONE, one["whatsapp_message"])
        many = api_more.data_complaints(allowed_branches(self.viewer), user=self.viewer)
        self.assertNotIn(PHONE, str(many))
        self.assertEqual(many["repeat_customers"][0]["phone"], STARS)
        self.assertEqual(api_more.data_complaints(allowed_branches(self.viewer), phone="0100", user=self.viewer)
                         ["count"], 0)
        self.assertEqual(api_more.data_complaints(allowed_branches(self.viewer), phone=PHONE, user=self.viewer)
                         ["count"], 2)
        mine = api_more.data_complaint(allowed_branches(self.bm), self.c.pk, None, user=self.bm)
        self.assertEqual(mine["phone"], PHONE)

    def test_ticking_the_box_shows_the_number(self):
        from ..permissions import forget_roles
        role = Role.objects.get(code="viewer")
        role.caps = role.caps + ["complaint_phone.view"]
        role.save()
        forget_roles()
        self.assertIn(PHONE, self.page(self.viewer, "complaint_detail", self.c.pk))

    def test_editing_without_the_number_keeps_it(self):
        from ..permissions import forget_roles
        sup = self.user("sup", "cs_supervisor")
        role = Role.objects.get(code="cs_supervisor")
        role.caps = [c for c in role.caps if c != "complaint_phone.view"]
        role.save()
        forget_roles()
        html = self.page(sup, "complaint_edit", self.c.pk)
        self.assertNotIn(PHONE, html)
        self.assertIn("readonly", html)
        r = self.client.post(reverse("complaint_edit", args=[self.c.pk]), {
            "phone": STARS, "customer": "علا", "branch": self.bahr.pk, "channel": "Hotline", "date": self.c.date,
            "order_time": "23:39", "complaint_time": "00:45", "type": "نقص عدد", "cause": "خطأ موظف فرع",
            "responsible": "الفرع - تعبئة", "details": "اتعدلت", "action": "إرسال النواقص",
            "reply": "تقبل الاعتذار", "compensated": "0"})
        self.assertEqual(r.status_code, 302)
        self.c.refresh_from_db()
        self.assertEqual((self.c.phone, self.c.details), (PHONE, "اتعدلت"))
