"""Complaints as one more report: the «💬 الشكاوى» tab on the dashboard, the reports list and the «new report» page,
the complaints dashboard, and where the call centre (no reports, complaints only) lands."""
import datetime
from urllib.parse import quote

from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from ..models import Branch, Complaint, Profile
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class ComplaintTabTests(LoggedIn):

    def setUp(self):
        self.bahr = Branch.objects.create(name="البحر")
        self.shorouk = Branch.objects.create(name="الشروق")
        self.today = timezone.localdate()

    def user(self, name, role, branches=()):
        u = User.objects.create_user(name, password="x", first_name=name)
        Profile.objects.create(user=u, role=role).branches.set(branches)
        return u

    def complaint(self, branch, days_ago=0, **extra):
        d = {"date": self.today - datetime.timedelta(days=days_ago), "branch": branch, "phone": "01000000055",
             "channel": "Hotline", "type": "نقص عدد", "cause": "خطأ موظف فرع", "responsible": "الفرع - تعبئة",
             "department": "التشغيل", "details": "ناقص", "action": "إرسال النواقص", "reply": "تقبل الاعتذار",
             "created_by": self.admin_user}
        d.update(extra)
        return Complaint.objects.create(**d)

    def test_tab_on_the_three_report_pages(self):
        for page, ours in (("dashboard", "complaint_dashboard"), ("list", "complaints"), ("entry", "complaint_new")):
            html = self.client.get(reverse(page)).content.decode()
            self.assertIn(f'href="{reverse(ours)}">💬 الشكاوى</a>', html, page)
            # asked for by name: its tab
            self.assertRedirects(self.client.get(reverse(page) + "?report=complaints"), reverse(ours),
                                 fetch_redirect_response=False)
        # on the complaint pages the tab is on and the report tabs go back to their page
        html = self.client.get(reverse("complaints")).content.decode()
        self.assertIn(f'<a class="on" href="{reverse("complaints")}">💬 الشكاوى</a>', html)
        self.assertIn(f'href="{reverse("list")}?report=maintenance"', html)
        html = self.client.get(reverse("complaint_new")).content.decode()
        self.assertIn(f'href="{reverse("entry")}?report=maintenance"', html)
        # editing one isn't «new»: no tabs
        c = self.complaint(self.bahr)
        self.assertNotIn("💬 الشكاوى</a>", self.client.get(reverse("complaint_edit", args=[c.pk])).content.decode())
        # complaints are a tab of «التقييمات» now, not a link of their own in the menu
        nav = self.client.get(reverse("dashboard")).content.decode().split('<nav class="nav">')[1].split("</nav>")[0]
        self.assertNotIn(f'href="{reverse("complaints")}"', nav)

    def test_inspector_without_complaints_sees_no_tab(self):
        insp = self.user("insp", "inspector", [self.bahr])
        self.client.force_login(insp)
        self.assertNotIn("💬 الشكاوى", self.client.get(reverse("entry")).content.decode())
        self.assertEqual(self.client.get(reverse("complaint_dashboard")).status_code, 403)

    def test_dashboard_numbers(self):
        for _ in range(3):
            self.complaint(self.bahr, compensated=True, comp_type="استرجاع نقدي", comp_cost=50)
        self.complaint(self.shorouk, final_status="تحميل", feedback="تم حل الشكوى بشكل مرضي")
        self.complaint(self.bahr, days_ago=400)                     # long ago: not in this period nor the last
        r = self.client.get(reverse("complaint_dashboard") + "?p=30")
        kpi = r.context["kpi"]
        self.assertEqual((kpi["total"], kpi["cost"], kpi["compensated"], kpi["open"]), (4, 150, 3, 3))
        self.assertIsNone(kpi["change"])                             # nothing in the 30 days before
        rows = r.context["rows"]
        self.assertEqual([(x["branch"].name, x["n"], x["open"]) for x in rows], [("البحر", 3, 3), ("الشروق", 1, 0)])
        self.assertEqual(sum(b["n"] for b in r.context["trend"]["buckets"]), 4)
        self.assertEqual(r.context["by_type"][0]["name"], "نقص عدد")
        self.assertEqual(r.context["repeat"][0]["n"], 4)
        self.assertEqual(dict((k, n) for k, _, n in r.context["stages"])["done"], 1)
        # one branch, compared with the period before it
        self.complaint(self.shorouk, days_ago=40)
        self.complaint(self.shorouk, days_ago=45)
        r = self.client.get(reverse("complaint_dashboard") + f"?p=30&branch={self.shorouk.pk}")
        self.assertEqual(r.context["kpi"]["total"], 1)
        self.assertEqual(r.context["kpi"]["change"]["diff"], -1)
        self.assertFalse(r.context["kpi"]["change"]["worse"])
        self.assertContains(r, "أقل")
        # «still open» opens the list with the same filter
        self.assertContains(r, "stage=open")
        listed = self.client.get(reverse("complaints") + "?stage=open").context["rows"]
        self.assertEqual(len(listed), 3)

    def test_dashboard_only_their_branches(self):
        self.complaint(self.bahr)
        self.complaint(self.shorouk)
        bm = self.user("bm", "branch_manager", [self.shorouk])
        self.client.force_login(bm)
        r = self.client.get(reverse("complaint_dashboard"))
        self.assertEqual(r.context["kpi"]["total"], 1)
        self.assertEqual([x["branch"].name for x in r.context["rows"]], ["الشروق"])

    def test_call_centre_lands_on_complaints(self):
        sup = self.user("sup", "cs_supervisor")
        # their job sees the quality reports too since 0134: here someone with complaints only
        sup.profile.caps = ["view_all", "complaint.view", "complaint.edit"]
        sup.profile.save()
        self.client.force_login(sup)
        # they see no report: each reports page opens its complaints tab
        for page, ours in (("dashboard", "complaint_dashboard"), ("list", "complaints"), ("entry", "complaint_new")):
            self.assertRedirects(self.client.get(reverse(page)), reverse(ours), fetch_redirect_response=False)
        nav = self.client.get(reverse("complaints")).content.decode().split('<nav class="nav">')[1].split("</nav>")[0]
        self.assertIn("شكوى جديدة", nav)
        self.assertIn(f'href="{reverse("complaints")}"', nav)
        self.assertNotIn(f'href="{reverse("list")}"', nav)
        # no report tabs beside a lone complaints tab
        self.assertNotIn('class="rtabs"', self.client.get(reverse("complaint_dashboard")).content.decode())

    def nav(self, user):
        self.client.force_login(user)
        return self.client.get(reverse("dashboard")).content.decode().split('<nav class="nav">')[1].split("</nav>")[0]

    def test_menu_link_named_after_what_they_make(self):
        from ..models import Role
        from ..permissions import forget_roles
        insp = self.user("insp", "inspector", [self.bahr])   # quality, maintenance … : several kinds
        self.assertIn("تسجيل جديد", self.nav(insp))
        bm = self.user("bm", "branch_manager", [self.bahr])   # branch visits only
        self.assertIn("زيارة جديدة", self.nav(bm))
        self.assertNotIn("تقييم جديد", self.nav(bm))
        # a job that fills in one checklist only: the checklist's own name
        from ..models import ReportType
        ReportType.objects.create(key="r9", name="تشيك ليست الافتتاح", mode="checklist")
        Role.objects.create(code="opener", name="فاتح الفرع", caps=["report.r9.edit", "report.r9.view"])
        forget_roles()
        opener = self.user("op", "opener", [self.bahr])
        nav = self.nav(opener)
        self.assertIn("تشيك ليست الافتتاح", nav)
        self.assertIn("?report=r9", nav)
        # and with complaints too: «تسجيل جديد»
        role = Role.objects.get(code="opener")
        role.caps = role.caps + ["complaint.edit"]
        role.save()
        forget_roles()
        self.assertIn("تسجيل جديد", self.nav(User.objects.get(pk=opener.pk)))


    def test_compensation_by_department(self):
        self.complaint(self.bahr, compensated=True, comp_type="استرجاع نقدي", comp_cost=50)
        self.complaint(self.bahr, compensated=True, comp_type="استرجاع نقدي", comp_cost=30)
        self.complaint(self.shorouk, compensated=True, comp_type="استرجاع نقدي", comp_cost=120,
                       department="الدليفري", charge_to="care")   # counted for its department whoever paid
        self.complaint(self.shorouk, department="الكول سنتر")         # no compensation: not listed
        r = self.client.get(reverse("complaint_dashboard"))
        rows = [(x["name"], x["n"], x["cost"], x["share"]) for x in r.context["dept_cost"]]
        self.assertEqual(rows, [("الدليفري", 1, 120, 60), ("التشغيل", 2, 80, 40)])
        self.assertContains(r, "تكلفة التعويض حسب الإدارة")
        self.assertContains(r, f"dept={quote('التشغيل')}")   # each row opens its department's complaints

    def test_charts_are_on_the_dashboard_not_on_the_list(self):
        self.complaint(self.bahr, capa_required=True, compensated=True, comp_type="استرجاع نقدي", comp_cost=50)
        self.complaint(self.shorouk, feedback="تم حل الشكوى بشكل مرضي")
        listed, board = (self.client.get(reverse(page)) for page in ("complaints", "complaint_dashboard"))
        for title in ("تكلفة التعويض حسب الإدارة", "حسب نوع المشكلة", "أكتر الأسباب", "حسب المسؤول",
                      "عملاء اشتكوا أكتر من مرة"):
            self.assertNotContains(listed, title)
            self.assertContains(board, title)
        # the list keeps how many there are, and how many wait for an action (the branch's, the department's)
        self.assertEqual(listed.context["total"], 2)
        self.assertEqual([(k, n) for k, _, n in listed.context["waiting"]], [("capa", 1), ("dept", 0)])
        self.assertEqual(len(listed.context["rows"]), 2)

    def test_a_cause_or_responsible_on_the_dashboard_opens_its_complaints(self):
        c = self.complaint(self.bahr)
        self.complaint(self.bahr, cause="", responsible="")        # no name: a bar without a link
        board = self.client.get(reverse("complaint_dashboard"))
        for param, name in (("cause", c.cause), ("resp", c.responsible)):
            self.assertContains(board, f'&amp;{param}={quote(name)}"')
            self.assertNotContains(board, f"{param}={quote('—')}")
            found = self.client.get(reverse("complaints"), {param: name}).context["rows"]
            self.assertEqual([x.pk for x in found], [c.pk])
