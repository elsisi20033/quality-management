"""The dashboard, targets and the analysis for management."""
import datetime
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from ..models import (
    Branch,
    Evaluation,
    EvaluationLine,
    Profile,
)
from .helpers import LoggedIn, make_item, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class DashboardTests(TestCase):
    """Management dashboard: numbers, periods, problems and branch scoping."""

    def setUp(self):
        self.gom = Branch.objects.create(name="البستان", type="sales", order=1)
        self.shorouk = Branch.objects.create(name="الشروق", type="sales", order=2)
        self.prod = Branch.objects.create(name="الإنتاج", type="production", order=3)
        self.a = make_item("نظافة الأرضيات", 10, "النظافة", 1, types=("sales", "production"))
        self.b = make_item("حرارة الثلاجات", 10, "سلامة الغذاء", 2, types=("sales", "production"))
        self.today = datetime.date(2026, 11, 30)

    def visit(self, branch, days_ago, ra, rb):
        e = Evaluation.objects.create(branch=branch, date=self.today - datetime.timedelta(days=days_ago))
        for item, r in ((self.a, ra), (self.b, rb)):
            EvaluationLine.objects.create(evaluation=e, item=item, item_name=item.name, section=item.section,
                                          max_score=10, rating=r, problem=r < 2)
        return e

    def build(self, user_branches=None, **params):
        from ..dashboard import build
        params.setdefault("p", "90")   # these tests place visits over the last 3 months
        return build(user_branches or Branch.objects.all(), params, self.today)

    def login_as(self, role, branches=()):
        u = User.objects.create_user(f"u_{role}", password="x")
        p = Profile.objects.create(user=u, role=role)
        p.branches.set(branches)
        self.client.force_login(u)

    def test_problem_status_rule(self):
        from ..report import problem_status
        # True = rated with a «problem» option in that visit, None = not rated
        self.assertIsNone(problem_status([False, False, None]))
        self.assertEqual(problem_status([True, False]), "improved")
        self.assertEqual(problem_status([True, None, True]), "recurring")
        self.assertEqual(problem_status([False, True]), "open")

    def test_kpis_and_ranking(self):
        self.visit(self.gom, 10, 2, 2)     # 100%
        self.visit(self.gom, 3, 2, 0)      # 50%
        self.visit(self.shorouk, 5, 1, 1)     # 50%
        self.visit(self.gom, 100, 0, 0)    # previous period (before the default 90 days): 0%
        d = self.build()
        k = d["kpi"]
        self.assertEqual(k["visits"], 3)
        self.assertEqual(k["avg"], Decimal("66.7"))       # mean of visit percentages
        self.assertEqual(k["prev_avg"], Decimal("0.0"))
        self.assertEqual(k["delta"], Decimal("66.7"))
        self.assertEqual((k["visited"], k["branches"]), (2, 3))
        self.assertEqual(k["below"], 1)                    # shorouk 50%; gom 75% is "mid", not below
        self.assertEqual([r["branch"] for r in d["rows"]], [self.shorouk, self.gom])  # weakest first
        gom = d["rows"][1]
        self.assertEqual((gom["avg"], gom["last"], gom["delta"]), (Decimal("75.0"), Decimal("50.0"), Decimal("-50.0")))
        self.assertEqual([n["branch"] for n in d["not_visited"]], [self.prod])

    def test_weak_items_sections_and_recurring(self):
        self.visit(self.gom, 20, 2, 1)
        self.visit(self.gom, 10, 2, 0)
        self.visit(self.shorouk, 5, 1, 2)
        d = self.build()
        self.assertEqual(d["weak"][0]["full"], self.b.name)          # 5 + 10 points lost
        self.assertEqual(d["weak"][0]["lost"], Decimal("15"))
        self.assertEqual(d["weak"][0]["branch_names"], ["البستان"])
        self.assertEqual(d["sections"][0]["name"], "سلامة الغذاء")    # weakest section first
        self.assertEqual(d["kpi"]["recurring"], 1)                    # حرارة الثلاجات at gom (1 then 0)
        self.assertEqual(d["kpi"]["open"], 1)                         # نظافة at shorouk, first time
        self.assertEqual(d["problems"][0]["branch"], self.gom)
        self.assertEqual((d["problems"][0]["times"], d["problems"][0]["last"]), (2, 0))

    def test_periods_and_filters(self):
        self.visit(self.gom, 40, 2, 2)
        self.visit(self.prod, 2, 0, 0)
        self.assertEqual(self.build(p="30")["kpi"]["visits"], 1)
        d = self.build(p="custom", **{"from": "2026-11-30", "to": "2026-10-01"})   # swapped dates are fine
        self.assertEqual((d["start"], d["end"]), (datetime.date(2026, 10, 1), self.today))
        self.assertEqual(self.build(p="bogus")["preset"], "month")
        from ..dashboard import period
        self.assertEqual(period({}, self.today), ("month", self.today.replace(day=1), self.today))   # default: this month
        self.assertEqual(self.build(type="production")["kpi"]["visits"], 1)
        self.assertEqual(self.build(branch=str(self.gom.pk))["rows"][0]["branch"], self.gom)
        self.assertEqual(self.build(p="30")["trend"]["unit"], "week")
        self.assertEqual(self.build(p="year")["trend"]["unit"], "month")

    def test_trend_chart_has_gaps_for_empty_weeks(self):
        self.visit(self.gom, 1, 2, 2)
        self.visit(self.gom, 25, 2, 0)
        t = self.build(p="30")["trend"]
        self.assertEqual(len(t["chart"]["points"]), 2)
        self.assertEqual(len(t["chart"]["paths"]), 2)   # weeks without visits break the line

    def test_page_and_branch_scope(self):
        self.visit(self.gom, 3, 2, 1)
        self.visit(self.shorouk, 3, 0, 0)
        self.login_as("branch_manager", [self.gom])
        r = self.client.get(reverse("dashboard"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "البستان")
        self.assertNotContains(r, "الشروق")
        # asking for another branch's id does not leak it
        r = self.client.get(reverse("dashboard"), {"branch": self.shorouk.pk})
        self.assertNotContains(r, "الشروق")

    def test_empty_period_and_bad_input(self):
        self.login_as("viewer")
        r = self.client.get(reverse("dashboard"), {"p": "custom", "from": "nonsense", "type": "x", "branch": "abc"})
        self.assertContains(r, "مفيش زيارات في الفترة دي")

    def test_home_redirects(self):
        self.login_as("viewer")
        self.assertRedirects(self.client.get("/"), reverse("dashboard"))
        self.client.logout()
        self.login_as("inspector", [self.gom])
        self.assertRedirects(self.client.get("/"), reverse("entry"))


class InsightsTests(LoggedIn):
    """Phase 3: targets per branch and per section, problems across the company, branches with few visits,
    keeping to the visit plan, and all of it in the weekly report."""

    def setUp(self):
        self.br = [Branch.objects.create(name=n, type="sales", order=i) for i, n in
                   enumerate(["البستان", "الشروق", "النخيل", "الميدان"])]
        self.a = make_item("نظافة الأرضيات", 10, "النظافة", 1)
        self.b = make_item("حرارة الثلاجات", 10, "سلامة الغذاء", 2)
        self.today = timezone.localdate()

    def visit(self, branch, days_ago, ra, rb, by=None):
        e = Evaluation.objects.create(branch=branch, date=self.today - datetime.timedelta(days=days_ago),
                                      created_by=by)
        for item, r in ((self.a, ra), (self.b, rb)):
            EvaluationLine.objects.create(evaluation=e, item=item, item_name=item.name, section=item.section,
                                          max_score=10, rating=r, problem=r < 2)
        return e

    def target(self, pct, branch=None, section=""):
        from ..models import Target
        return Target.objects.create(kind="quality", branch=branch, section=section, percent=Decimal(pct))

    def build(self, **params):
        from ..dashboard import build
        params.setdefault("p", "30")
        return build(Branch.objects.all(), params, self.today)

    def person(self, name, role, branches=()):
        u = User.objects.create_user(name, password="x", first_name=name)
        Profile.objects.create(user=u, role=role).branches.set(branches)
        return u

    # ---------- targets ----------

    def test_most_specific_target_counts(self):
        from ..insights import Targets
        g, s = self.br[0], self.br[1]
        self.assertIsNone(Targets("quality").get(g.pk))
        self.target("85")
        self.target("95", section="سلامة الغذاء")
        self.target("80", branch=g)
        self.target("70", branch=g, section="النظافة")
        t = Targets("quality")
        self.assertEqual(t.get(), Decimal("85"))
        self.assertEqual(t.get(s.pk), Decimal("85"))                        # no own target: the general one
        self.assertEqual(t.get(g.pk), Decimal("80"))
        self.assertEqual(t.get(g.pk, "النظافة"), Decimal("70"))            # this branch and section
        self.assertEqual(t.get(g.pk, "سلامة الغذاء"), Decimal("95"))       # the section for every branch
        self.assertEqual(t.get(s.pk, "النظافة"), Decimal("85"))
        self.assertIsNone(Targets("maintenance").get(g.pk))                 # per report

    def test_dashboard_against_targets(self):
        from ..insights import target_status
        self.assertEqual([target_status(Decimal(p), Decimal("90")) for p in ("90", "85", "84.9")],
                         ["hit", "near", "far"])
        g, s, t = self.br[:3]
        self.visit(g, 2, 2, 2)      # 100%
        self.visit(s, 2, 2, 1)      # 75%
        self.visit(t, 2, 1, 2)      # 75%
        self.target("90")
        self.target("75", branch=t)
        self.target("100", section="النظافة")
        d = self.build()
        rows = {r["branch"]: r for r in d["rows"]}
        self.assertEqual(rows[g]["t_status"], "hit")
        self.assertEqual((rows[s]["t_status"], rows[s]["t_gap"]), ("far", Decimal("-15.0")))
        self.assertEqual(rows[t]["t_status"], "hit")                        # its own lower target
        self.assertEqual((d["kpi"]["hit"], d["kpi"]["near"], d["kpi"]["far"]), (2, 0, 1))
        self.assertEqual(d["kpi"]["target"], Decimal("90"))
        secs = {x["name"]: x for x in d["sections"]}
        self.assertEqual(secs["النظافة"]["target"], Decimal("100"))
        self.assertEqual(secs["سلامة الغذاء"]["target"], Decimal("90"))
        m = d["matrix"]
        self.assertEqual(m["cols"], ["النظافة", "سلامة الغذاء"])
        trow = next(r for r in m["rows"] if r["branch"] == t)
        self.assertEqual([(c["pct"], c["t_status"]) for c in trow["cells"]],
                         [(Decimal("50.0"), "far"), (Decimal("100.0"), "hit")])
        html = self.client.get(reverse("dashboard") + "?p=30").content.decode()
        self.assertIn("الفروع × الأقسام", html)
        self.assertIn("فروع تحت الهدف", html)
        self.assertIn('class="tgt"', html)

    def test_targets_page(self):
        from ..models import Target
        g = self.br[0]
        url = reverse("targets")
        r = self.client.get(url)
        self.assertContains(r, "كل الفروع (الهدف العام)")
        self.assertContains(r, "سلامة الغذاء")
        cols = ["", "النظافة", "سلامة الغذاء"]
        self.client.post(url, {"report": "quality", "t_0_0": "90", f"t_{g.pk}_2": "٩٥٫٥"})
        self.assertEqual(Target.objects.get(branch=None, section="").percent, Decimal("90"))
        self.assertEqual(Target.objects.get(branch=g, section=cols[2]).percent, Decimal("95.5"))
        r = self.client.get(url)
        self.assertContains(r, 'placeholder="90"')                         # an empty box shows what it gets
        self.client.post(url, {"report": "quality", "t_0_0": "88"})          # emptied boxes are removed
        self.assertEqual(list(Target.objects.values_list("percent", flat=True)), [Decimal("88.0")])
        r = self.client.post(url, {"report": "quality", "t_0_0": "120"}, follow=True)
        self.assertContains(r, "لازم يكون رقم")
        self.assertEqual(Target.objects.get().percent, Decimal("88.0"))     # nothing saved
        # the quality manager sets them; a branch manager doesn't even see the page
        from ..permissions import can
        self.assertTrue(can(self.person("qm", "quality_manager"), "targets.edit"))
        self.client.force_login(self.person("bm", "branch_manager", [g]))
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, {"t_0_0": "50"}).status_code, 403)

    # ---------- across the company ----------

    def test_problems_across_branches_and_advice(self):
        # the fridges fail in 3 of 4 branches, in most visits: the procedure; the floors in 3, now and then: training
        for i, br in enumerate(self.br):
            self.visit(br, 3, 2 if i == 3 else 1, 0 if i < 3 else 2)
            self.visit(br, 6, 2, 0 if i < 3 else 2)
            self.visit(br, 9, 2, 2)
        d = self.build()
        co = {it["full"]: it for it in d["company"]}
        self.assertEqual(co[self.b.name]["branches_n"], 3)
        self.assertEqual(co[self.b.name]["advice"], "procedure")            # 6 of 12 visits
        self.assertEqual(co[self.a.name]["advice"], "training")             # 3 of 12
        self.assertEqual(d["company"][0]["full"], self.b.name)
        from ..insights import company_problems
        one = {"label": "x", "full": "x", "section": "", "seen": 2, "bad": 2, "fail_rate": 100,
               "branch_names": ["أ"]}
        self.assertEqual(company_problems([one], 4), [])                     # one branch is that branch's problem
        self.assertEqual(company_problems([one], 1), [])
        r = self.client.get(reverse("analysis") + "?p=90")
        self.assertContains(r, "مشاكل على مستوى الشركة")
        self.assertContains(r, "مراجعة الإجراء")

    def test_few_visits(self):
        g, s, t, m = self.br
        for days in range(1, 7):
            self.visit(g, days, 2, 2)
            self.visit(s, days, 2, 2)
        self.visit(t, 20, 2, 2)
        d = self.build()
        self.assertEqual([r["branch"] for r in d["few_visits"]], [t])       # 1 visit, the average is 13 / 3
        self.assertEqual(d["few_visits"][0]["days"], 20)
        self.assertEqual([r["branch"] for r in d["not_visited"]], [m])

    # ---------- keeping to the plan ----------

    def test_plan_compliance(self):
        from ..insights import plan_compliance
        from ..models import PlannedVisit
        insp = self.person("insp", "inspector", self.br)
        other = self.person("other", "inspector", self.br)
        day = lambda n: self.today - datetime.timedelta(days=n)   # noqa: E731
        for n, br in ((10, self.br[0]), (9, self.br[1]), (8, self.br[2])):
            PlannedVisit.objects.create(date=day(n), branch=br, assignee=insp)
        PlannedVisit.objects.create(date=day(5), branch=self.br[0], assignee=other)
        PlannedVisit.objects.create(date=self.today + datetime.timedelta(days=1), branch=self.br[3], assignee=insp)
        self.visit(self.br[0], 10, 2, 2, by=insp)                          # on the day
        c = plan_compliance(day(27), self.today + datetime.timedelta(days=3), self.today)
        rows = {r["u"]: r for r in c["rows"]}
        self.assertEqual(c["rows"][0]["u"], other)                          # worst first
        self.assertEqual(rows[other]["pct"], 0)
        r = rows[insp]
        self.assertEqual((r["planned"], r["done"], r["on_day"], r["missed"], r["left"]), (4, 1, 1, 2, 1))
        self.assertEqual(r["pct"], 33)                                      # of the 3 already due
        self.assertEqual(c["total"]["missed"], 3)
        self.client.force_login(insp)
        r = self.client.get(reverse("plan"))
        self.assertContains(r, "الالتزام بالخطة")

    # ---------- weekly report ----------

    def test_weekly_report_has_it_all(self):
        from django.template.loader import render_to_string

        from ..digest import build
        from ..models import DigestSettings, PlannedVisit
        week = datetime.date(2026, 11, 28)
        self.today = week + datetime.timedelta(days=6)
        for i, br in enumerate(self.br):
            self.visit(br, 1, 2 if i == 3 else 1, 0 if i < 3 else 2)
        self.target("90")
        insp = self.person("insp", "inspector", self.br)
        PlannedVisit.objects.create(date=week, branch=self.br[0], assignee=insp)
        ds = DigestSettings.get()
        data = build(week, ds, now=timezone.make_aware(datetime.datetime(2026, 12, 5, 10)))
        q = next(s for s in data["sections"] if s["t"].key == "quality")["d"]
        self.assertEqual(q["rows"][-1]["branch"], self.br[3])               # the best one last
        self.assertTrue(q["company"])
        self.assertEqual(data["plan"]["rows"][0]["month"]["missed"], 1)
        self.assertIn("capa_late", data["approval"])
        html = render_to_string("quality/digest_pdf.html", {**data, "report_title": "x", "scope": "x",
                                                            "generated_by": "x"})
        for text in ("أحسن وأضعف فرع", "مشاكل على مستوى الشركة", "الالتزام آخر 4 أسابيع", "الأقسام قصاد الهدف",
                     "الميدان"):
            self.assertIn(text, html)
