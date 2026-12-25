"""The API and the Claude connection (MCP) reach every part of the app: every page has its endpoint, every endpoint
has its tool in both MCP servers, and each new part answers with the same permission as its page."""
import ast
import datetime
import re
from pathlib import Path

from django.contrib.auth.models import User
from django.utils import timezone

from .. import api_more, owned
from ..api import ApiError, data_evaluation, data_evaluations, data_items
from ..api_more.coverage import IN_API, NOT_IN_API
from ..models import (ApiToken, ApprovalPolicy, Branch, CauseType, Department, DeptAction, Evaluation, EvaluationLine,
                      Item, Profile, Role, SavedReport, Target)
from ..permissions import allowed_branches, forget_roles
from ..presence_labels import PAGES
from .helpers import ApprovalSetup, LoggedIn, make_item, setUpModule, tearDownModule  # noqa: F401  (run around the tests)

MCP = Path(__file__).resolve().parents[2] / "mcp_server"
# only over the remote MCP: they are about writing the monthly summary
REMOTE_ONLY = {"monthly_summary_task", "save_monthly_summary"}
REMOTE = ("remote.py", "remote_more.py")   # the remote server's tools are in two files
# PDF files: a program downloads them with its key; Claude reads the same numbers with periodic_reports
FILES = {"weekly/<int:pk>.pdf", "monthly/<int:pk>.pdf"}


def tools(file):
    """The names of the MCP tools in this file (read without running it)."""
    return {f.name for f in ast.parse((MCP / file).read_text(encoding="utf-8")).body
            if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and f.decorator_list}


class CoverageTests(LoggedIn):
    def test_every_page_is_in_the_api_or_says_why_not(self):
        missing = sorted(set(PAGES) - set(IN_API) - set(NOT_IN_API))
        self.assertEqual(missing, [], "add these pages to IN_API or NOT_IN_API in quality/api_more/coverage.py")
        self.assertEqual((set(IN_API) | set(NOT_IN_API)) - set(PAGES), set())
        self.assertEqual(set(IN_API) & set(NOT_IN_API), set())

    def test_the_endpoints_named_are_real(self):
        from .. import urls
        self.assertEqual(set(IN_API.values()) - {p.name for p in urls.urlpatterns}, set())

    def test_both_mcp_servers_have_the_same_tools(self):
        self.assertEqual(set().union(*map(tools, REMOTE)) - REMOTE_ONLY, tools("quality_mcp.py"))

    def test_every_endpoint_has_a_tool(self):
        code = (MCP / "quality_mcp.py").read_text(encoding="utf-8")
        for path, *_ in api_more.ROUTES:
            if path in FILES:
                continue
            wanted = re.sub(r"/?<int:pk>", "", path)
            self.assertIn(wanted, code, f"no tool in quality_mcp.py reads «{path}»")


class NewPartsTests(ApprovalSetup):
    """A visit with a delivery problem (item «a») and a problem of the branch (item «b»), approved."""

    def setUp(self):
        super().setUp()
        self.boss = User.objects.create_superuser("boss", "", "x", first_name="المدير")
        self.delivery, _ = Department.objects.get_or_create(name="الدليفري")
        for code, dept in (("dlv", self.delivery), ("other", Department.objects.create(name="إدارة تانية"))):
            Role.objects.create(code=code, name=code, department=dept, caps=["dept_items.view"],
                                parent=Role.objects.get(code="admin"))
        forget_roles()
        owned.set_item_department(self.a, self.delivery.pk)
        self.save_visit(ra=0, rb=1)
        self.e = Evaluation.objects.get(date=self.date)
        self.approve(self.e)
        self.e.refresh_from_db()

    def call(self, fn, *args, user=None, **kw):
        user = user or self.boss
        return fn(allowed_branches(user), *args, user=user, **kw)

    def refused(self, fn, *args, user, **kw):
        with self.assertRaises(ApiError) as cm:
            self.call(fn, *args, user=user, **kw)
        self.assertEqual(cm.exception.status, 403)

    def test_every_new_endpoint_answers_over_http(self):
        _, key = ApiToken.issue("test", self.boss)
        self.client.logout()
        for path in ("departments", "department-items", "approvals", "actions/followup", "analysis", "readings",
                     "targets", "plan/followup", "settings", "saved-reports", "deleted-items"):
            r = self.client.get("/api/v1/" + path, HTTP_AUTHORIZATION=f"Bearer {key}")
            self.assertEqual(r.status_code, 200, (path, r.content[:300]))
        r = self.client.get("/api/v1/saved-reports/999", HTTP_AUTHORIZATION=f"Bearer {key}")
        self.assertEqual(r.status_code, 404)

    def test_a_departments_items_are_told_apart_in_a_report(self):
        d = self.call(data_evaluation, self.e.pk, lambda p: p.pk)
        self.assertEqual(d["percent"], 50)                                 # the branch's own item only
        self.assertEqual([(r["department"], r["percent"]) for r in d["department_levels"]], [("الدليفري", 0)])
        lines = {l["item_id"]: l["department"] for s in d["sections"] for l in s["lines"]}
        self.assertEqual(lines, {self.a.pk: "الدليفري", self.b.pk: None})
        self.assertEqual(self.call(data_evaluations)["results"][0]["department_levels"][0]["problems"], 1)
        items = {i["id"]: i["department"] for i in data_items(user=self.boss)["results"]}
        self.assertEqual(items[self.a.pk], "الدليفري")

    def test_department_items_only_for_that_department(self):
        dlv, other = self.user("dlv1", "dlv", [self.branch]), self.user("other1", "other", [self.branch])
        got = self.call(api_more.data_department_items, user=dlv)
        self.assertEqual([(r["item"], r["sent_for"], r["state"]) for r in got["results"]],
                         [("نظافة الثلاجة", "owned", "open")])
        # another department can't read them, even by asking for this one
        self.assertEqual(self.call(api_more.data_department_items, department=self.delivery.pk, user=other)["count"], 0)
        self.bm.profile.caps = ["report.quality.view"]   # without «بنود الإدارات»
        self.bm.profile.save()
        self.refused(api_more.data_department_items, user=User.objects.get(pk=self.bm.pk))
        DeptAction.objects.update(state="sent")
        self.assertEqual(self.call(api_more.data_department_items, "sent")["count"], 1)

    def test_an_item_sent_because_of_its_cause(self):
        a = self.e.actions.get()
        a.cause_type = CauseType.objects.create(name="صيانة", department=self.delivery)
        a.dept, a.dept_at, a.verify = self.delivery, timezone.now(), "not_done"
        a.save()
        rows = self.call(api_more.data_department_items)["results"]
        self.assertEqual({r["sent_for"] for r in rows}, {"cause", "owned"})
        action = self.call(api_more.data_actions)["results"][0]
        self.assertEqual((action["cause_type"], action["department"]["name"], action["done_check"]["result"]),
                         ("صيانة", "الدليفري", "not_done"))

    def test_departments_board(self):
        day = self.date.isoformat()
        rows = {r["name"]: r for r in self.call(api_more.data_departments, day, day)["results"]}
        self.assertEqual(rows["الدليفري"]["items_in_branch_reports"]["average_percent"], 0)
        self.assertEqual(rows["الدليفري"]["items_in_branch_reports"]["actions_waiting"], 1)
        self.refused(api_more.data_departments, user=self.user("dlv2", "dlv", [self.branch]))

    def test_approvals_say_whose_turn_it_is(self):
        mine = self.call(api_more.data_approvals, user=self.bm)
        self.assertEqual([(r["evaluation_id"], r["waiting_on_you"]) for r in mine["results"]], [(self.e.pk, True)])
        self.assertNotIn("this_month", mine)   # the approvers' numbers
        qm = self.call(api_more.data_approvals, user=self.qm)
        self.assertEqual(qm["waiting_on_you"], 0)
        self.assertEqual(qm["this_month"]["visits"], Evaluation.objects.filter(
            date__gte=timezone.localdate().replace(day=1)).count())

    def test_action_followup(self):
        day = self.date.isoformat()
        d = self.call(api_more.data_action_followup, day, day, user=self.qm)
        self.assertEqual((d["total"]["total"], d["total"]["waiting"]), (1, 1))
        self.assertEqual(d["branches"][0]["branch"]["name"], "البستان")
        self.refused(api_more.data_action_followup, user=self.insp)
        ApprovalPolicy.objects.filter(kind="quality").update(capa=False)
        self.assertFalse(self.call(api_more.data_action_followup, user=self.qm)["enabled"])

    def test_the_edit_history_needs_its_permission(self):
        """«سجل التعديلات» used to reach everyone who may open the report."""
        shown = lambda u: self.call(data_evaluation, self.e.pk, lambda p: p.pk, user=u)["history"]
        self.assertTrue(shown(self.boss))
        self.bm.profile.caps = ["report.quality.view"]
        self.bm.profile.save()
        self.assertIsNone(shown(User.objects.get(pk=self.bm.pk)))

    def test_a_reports_items_need_the_report(self):
        with self.assertRaises(ApiError) as cm:
            data_items(user=self.user("dlv3", "dlv", [self.branch]))
        self.assertEqual(cm.exception.status, 403)
        self.assertTrue(data_items(user=self.insp)["count"])   # fills it in


class AnalysisAndSettingsTests(LoggedIn):
    def setUp(self):
        self.today = timezone.localdate()
        self.branch, self.hidden = Branch.objects.create(name="مدينة نصر"), Branch.objects.create(name="المعادي")
        self.item = make_item("حرارة الثلاجة", section="التخزين")
        Item.objects.filter(pk=self.item.pk).update(min_value=0, max_value=5, unit="°")
        for branch, value, rating in ((self.branch, 9, 0), (self.hidden, 3, 2)):
            e = Evaluation.objects.create(branch=branch, date=self.today)
            EvaluationLine.objects.create(evaluation=e, item=self.item, item_name=self.item.name, max_score=10,
                                          section="التخزين", rating=rating, problem=rating < 2, value=value,
                                          min_value=0, max_value=5, unit="°")
        self.one = User.objects.create_user("one", password="x")   # sees one branch
        Profile.objects.create(user=self.one, role="inspector",
                               caps=["report.quality.view", "analysis.view", "builder.view", "pending.view"]
                               ).branches.set([self.branch])
        self.nobody = User.objects.create_user("nobody", password="x")
        Profile.objects.create(user=self.nobody, role="inspector", caps=["report.quality.view"])

    def call(self, fn, *args, user=None, **kw):
        user = user or self.admin_user
        return fn(allowed_branches(user), *args, user=user, **kw)

    def test_analysis_and_readings_follow_the_persons_branches(self):
        self.assertEqual(self.call(api_more.data_item_analysis)["reports_read"], 2)
        mine = self.call(api_more.data_item_analysis, user=self.one)
        self.assertEqual((mine["reports_read"], mine["top"][0]["by_branch"][0]["name"]), (1, "مدينة نصر"))
        self.assertEqual((self.call(api_more.data_readings)["count"],
                          self.call(api_more.data_readings)["out_of_range"]), (2, 1))
        self.assertEqual([r["branch"]["name"] for r in self.call(api_more.data_readings, user=self.one)["results"]],
                         ["مدينة نصر"])
        before = (self.today - datetime.timedelta(days=9)).isoformat()
        self.assertEqual(self.call(api_more.data_item_analysis, before, before)["reports_read"], 0)

    def test_a_saved_report_runs_with_the_readers_permissions(self):
        r = SavedReport.objects.create(name="كل التقارير", source="evaluations", owner=self.admin_user, everyone=True,
                                       query=f"data=evaluations&run=1&from={self.today}&to={self.today}&c=branch&c=pct")
        self.assertEqual(self.call(api_more.data_saved_report, r.pk)["count"], 2)
        self.assertEqual([row[0] for row in self.call(api_more.data_saved_report, r.pk, user=self.one)["rows"]],
                         ["مدينة نصر"])
        r.everyone = False
        r.save()
        self.assertEqual(self.call(api_more.data_saved_reports, user=self.one)["results"], [])
        with self.assertRaises(ApiError):
            self.call(api_more.data_saved_report, r.pk, user=self.one)

    def test_targets_settings_and_deleted_items(self):
        Target.objects.create(kind="quality", percent=90)
        self.assertEqual(self.call(api_more.data_targets)["results"][0]["percent"], 90)
        s = self.call(api_more.data_settings)
        self.assertEqual(set(s), {"general", "report_types", "cause_types", "alerts"})
        CauseType.objects.create(name="سبب ممسوح").delete()
        self.assertIn("سبب ممسوح", [r["name"] for r in self.call(api_more.data_deleted_items)["results"]])

    def test_without_the_pages_permission_nothing_is_given(self):
        for fn in (api_more.data_departments, api_more.data_department_items, api_more.data_approvals,
                   api_more.data_action_followup, api_more.data_item_analysis, api_more.data_readings,
                   api_more.data_targets, api_more.data_plan_followup, api_more.data_settings,
                   api_more.data_saved_reports, api_more.data_deleted_items):
            with self.subTest(fn.__name__), self.assertRaises(ApiError) as cm:
                self.call(fn, user=self.nobody)
            self.assertEqual(cm.exception.status, 403)
