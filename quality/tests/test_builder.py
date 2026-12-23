"""«صانع التقارير»: building a report from each kind of data, filters, grouping with totals, who sees what,
the Excel file, saving / sharing / deleting, and its settings in «الإعدادات العامة»."""
import datetime
from decimal import Decimal

from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from .. import general
from ..models import Branch, Complaint, Evaluation, EvaluationLine, GeneralSettings, Profile, SavedReport
from .helpers import LoggedIn, make_item


class BuilderTests(LoggedIn):
    def setUp(self):
        self.addCleanup(general.forget)
        self.today = timezone.localdate()
        self.nasr = Branch.objects.create(name="مدينة نصر")
        self.maadi = Branch.objects.create(name="المعادي")
        self.a = make_item("نظافة الأرضيات", section="النظافة")
        self.b = make_item("درجة حرارة الثلاجة", section="التخزين")
        self.visit(self.nasr, 1, 2, 2)     # 100%
        self.visit(self.nasr, 3, 2, 0)     # 50%
        self.visit(self.maadi, 2, 1, 1)    # 50%
        self.complaint(self.nasr, "تأخير", 50)
        self.complaint(self.nasr, "تأخير", 0)
        self.complaint(self.maadi, "نقص عدد", 30, phone="01011112222")

    def visit(self, branch, days_ago, ra, rb):
        e = Evaluation.objects.create(branch=branch, date=self.today - datetime.timedelta(days=days_ago))
        for item, r in ((self.a, ra), (self.b, rb)):
            EvaluationLine.objects.create(evaluation=e, item=item, item_name=item.name, section=item.section,
                                          max_score=10, rating=r, problem=r < 2)
        return e

    def complaint(self, branch, kind, cost, phone="01000000000"):
        return Complaint.objects.create(date=self.today, branch=branch, phone=phone, type=kind, cause="سبب",
                                        responsible="الفرع", channel="Hotline", details="…", action="اعتذار",
                                        reply="تمام", compensated=bool(cost), comp_cost=Decimal(cost))

    def page(self, query):
        r = self.client.get(reverse("builder") + "?" + query)
        self.assertEqual(r.status_code, 200)
        return r

    def result(self, query):
        return self.page(query).context["result"]

    def test_hub_lists_every_kind_of_data(self):
        r = self.page("")
        self.assertEqual([s.key for s in r.context["sources"]],
                         ["evaluations", "lines", "actions", "complaints", "suppliers", "plan"])

    def test_report_rows_with_percentage(self):
        res = self.result("data=evaluations&run=1&c=branch&c=pct&sort=pct&desc=1")
        self.assertEqual(res.count, 3)
        self.assertEqual([[c.text for c in row] for row in res.rows],
                         [["مدينة نصر", "100"], ["المعادي", "50"], ["مدينة نصر", "50"]])   # a tie: newest first
        self.assertEqual(res.rows[0][1].tone, "good")

    def test_group_by_branch_with_average(self):
        res = self.result("data=evaluations&run=1&g1=branch&m=avg:pct&sort=avg:pct&desc=1")
        self.assertTrue(res.grouped)
        self.assertEqual(res.headers, ["الفرع", "العدد", "% من الإجمالي", "متوسط النسبة %"])
        rows = {row[0].text: [c.text for c in row[1:]] for row in res.rows}
        self.assertEqual(rows["مدينة نصر"], ["2", "66.7%", "75%"])
        self.assertEqual(rows["المعادي"], ["1", "33.3%", "50%"])
        self.assertEqual([c.text for c in res.total], ["الإجمالي", "3", "100%", "66.7%"])
        self.assertEqual(res.chart[0]["label"], "مدينة نصر")

    def test_filters(self):
        res = self.result("data=evaluations&run=1&c=branch&fk=pct&fo=lte&fv=60")
        self.assertEqual(res.count, 2)
        res = self.result(f"data=evaluations&run=1&c=branch&b={self.maadi.pk}")
        self.assertEqual([row[0].text for row in res.rows], ["المعادي"])
        res = self.result("data=complaints&run=1&c=type&fk=type&fo=eq&fv=تأخير")
        self.assertEqual(res.count, 2)
        res = self.result("data=complaints&run=1&c=type&fk=compensated&fo=eq&fv=1")
        self.assertEqual(res.count, 2)

    def test_items_grouped_by_section_with_problem_rate(self):
        res = self.result("data=lines&run=1&g1=section&m=rate:problem")
        rows = {row[0].text: [c.text for c in row[1:]] for row in res.rows}
        self.assertEqual(rows["التخزين"], ["3", "50%", "66.7%"])   # 0 and 1 of 2 are problems
        self.assertEqual(rows["النظافة"], ["3", "50%", "33.3%"])

    def test_yes_no_fields_use_their_own_words(self):
        """A yes / no column shows words that fit it («اتعوّض» / «ماتعوّضش»), not «أه», in the table, the filter
        and the totals."""
        r = self.page("data=complaints&run=1&c=branch&c=compensated")
        cells = sorted(row[1].text for row in r.context["result"].rows)
        self.assertEqual(cells, ["اتعوّض", "اتعوّض", "ماتعوّضش"])
        measures = dict(r.context["measures"])
        self.assertEqual(measures["rate:compensated"], "نسبة «اتعوّض»")
        self.assertEqual(measures["yes:documented"], "عدد «موثقة»")
        self.assertNotIn("أه", " ".join(measures.values()))
        self.assertEqual(r.context["field_info"]["compensated"]["choices"], [["1", "اتعوّض"], ["0", "ماتعوّضش"]])

    def test_totals_without_grouping_show_over_all_rows(self):
        """«نسبة «اتعوّض»» chosen without a grouping used to do nothing: now it is worked out over every row."""
        r = self.page("data=complaints&run=1&c=branch&m=rate:compensated&m=yes:compensated&m=sum:comp_cost")
        res = r.context["result"]
        self.assertEqual(len(res.rows), 3)   # the list stays
        self.assertEqual([(name, cell.text) for name, cell in res.summary],
                         [("نسبة «اتعوّض»", "66.7%"), ("عدد «اتعوّض»", "2"), ("مجموع تكلفة التعويض", "80")])
        self.assertContains(r, "نسبة «اتعوّض»: <b")

    def test_complaints_by_month_with_cost(self):
        res = self.result("data=complaints&run=1&g1=date&p1=month&m=sum:comp_cost")
        self.assertEqual(len(res.rows), 1)
        self.assertEqual(res.rows[0][1].text, "3")
        self.assertEqual(res.rows[0][3].text, "80")

    def test_period_leaves_out_older_rows(self):
        old = self.today - datetime.timedelta(days=200)
        res = self.result(f"data=evaluations&run=1&c=date&from={old}&to={old}")
        self.assertEqual(res.count, 0)

    def test_excel(self):
        r = self.client.get(reverse("builder_xlsx") + "?data=complaints&run=1&g1=branch")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.content.startswith(b"PK"))
        r = self.client.get(reverse("builder_pdf") + "?data=complaints&run=1&g1=branch")
        self.assertTrue(r.content.startswith(b"%PDF"))

    def test_files_made_in_the_background(self):
        from .. import exports
        from ..models import Notification, ReportExport
        r = self.client.post(reverse("export_start"), {"source": "builder", "fmt": "xlsx", "data": "complaints",
                                                       "run": "1", "g1": "type"}, headers={"x-requested-with": "fetch"})
        self.assertEqual(r.status_code, 200)
        job = ReportExport.objects.get()
        self.assertIn("شكاوى العملاء", job.title)
        exports.work_now()
        job.refresh_from_db()
        self.assertEqual(job.status, "done")
        self.assertTrue(Notification.objects.filter(user=self.admin_user, kind="exports").exists())

    def login_as(self, role, branches=()):
        u = User.objects.create_user(f"u_{role}", password="x", first_name=role)
        Profile.objects.create(user=u, role=role).branches.set(branches)
        self.client.force_login(u)
        return u

    def test_needs_permission(self):
        self.login_as("inspector")
        self.assertEqual(self.client.get(reverse("builder")).status_code, 403)

    def builder_role(self, export):
        """Logs in a branch manager whose job opens the builder, with or without the export permission."""
        from ..models import Role
        role = Role.objects.get(code="branch_manager")
        role.caps = [c for c in role.caps if c != "export.view"] + ["builder.view", "complaint.view"]
        if export:
            role.caps.append("export.view")
        role.save()
        self.login_as("branch_manager", [self.maadi])

    def test_files_need_the_export_permission(self):
        """The builder without «تصدير»: the report shows on the page, with no Excel / PDF by any way."""
        from ..models import ReportExport
        self.builder_role(export=False)
        query = "?data=complaints&run=1&g1=branch"
        self.assertNotContains(self.page(query[1:]), ">Excel</button>")
        for name in ("builder_xlsx", "builder_pdf"):
            self.assertEqual(self.client.get(reverse(name) + query).status_code, 403, name)
        self.client.post(reverse("export_start"), {"source": "builder", "fmt": "xlsx", "data": "complaints",
                                                   "run": "1"}, headers={"x-requested-with": "fetch"})
        self.assertFalse(ReportExport.objects.exists())

    def test_files_with_the_export_permission(self):
        self.builder_role(export=True)
        query = "?data=complaints&run=1&g1=branch"
        self.assertContains(self.page(query[1:]), ">Excel</button>")
        self.assertEqual(self.client.get(reverse("builder_xlsx") + query).status_code, 200)

    def test_only_allowed_branches_and_no_phone_without_permission(self):
        from ..models import Role
        role = Role.objects.get(code="branch_manager")
        role.caps = list(role.caps) + ["builder.view"]
        role.save()
        role.caps = [c for c in role.caps if c != "complaint_phone.view"]
        role.save()
        self.login_as("branch_manager", [self.maadi])
        res = self.result("data=complaints&run=1&c=branch")
        self.assertEqual([row[0].text for row in res.rows], ["المعادي"])
        self.assertNotIn("phone", self.page("data=complaints").context["fields"])
        res = self.result("data=complaints&run=1&c=phone&c=branch")
        self.assertEqual(res.headers, ["الفرع"])

    def test_save_share_and_delete(self):
        query = "data=complaints&run=1&g1=type"
        r = self.client.post(reverse("builder_save"), {"name": "الشكاوى لكل نوع", "query": query,
                                                       "roles": ["viewer"]})
        report = SavedReport.objects.get()
        self.assertRedirects(r, reverse("builder") + f"?{report.query}&saved={report.pk}",
                             fetch_redirect_response=False)
        self.assertEqual(report.roles, ["viewer"])
        viewer = self.login_as("viewer")
        self.assertEqual([x.name for x in self.page("").context["saved"]], ["الشكاوى لكل نوع"])
        # only the owner deletes it
        self.assertEqual(self.client.post(reverse("builder_delete", args=[report.pk])).status_code, 404)
        self.client.force_login(self.admin_user)
        self.client.post(reverse("builder_delete", args=[report.pk]))
        self.assertFalse(SavedReport.objects.exists())
        from ..models import DeletedRecord
        self.assertTrue(DeletedRecord.objects.exists())   # kept in «المحذوفات»
        self.assertTrue(viewer.pk)

    def test_settings_switch_off_a_kind_of_data_and_cap_rows(self):
        s = GeneralSettings.get()
        s.builder_sources = ["evaluations"]
        s.builder_rows = 2
        s.save()
        general.forget()
        self.assertEqual([x.key for x in self.page("").context["sources"]], ["evaluations"])
        self.assertNotIn("src", self.page("data=complaints").context)
        res = self.result("data=evaluations&run=1&c=branch")
        self.assertEqual(res.count, 2)
        self.assertTrue(res.truncated)

    def test_settings_screen_rows_and_default_period(self):
        s = GeneralSettings.get()
        s.builder_screen = 20
        s.builder_days = 2
        s.save()
        general.forget()
        r = self.page("data=evaluations")
        self.assertEqual(r.context["spec"].start, self.today - datetime.timedelta(days=1))
        self.assertEqual(r.context["result"].count, 1)   # the visits of the last 2 days (today and yesterday) only
