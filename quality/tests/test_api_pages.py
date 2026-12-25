"""The API gives what the pages show: the dashboards, a claim with its photos, the team, the substitutes, the errors,
the notifications, the critical item, the monthly summaries and the reports' files, each to whoever may open its page."""
import datetime
import importlib.util
import sys
from pathlib import Path
from unittest import skipUnless

from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from .. import api_more
from ..api import ApiError, data_branches
from ..models import (ApiToken, AppError, Branch, ClaimPhoto, ClaimStaffProblem, Complaint, Delegation, Evaluation,
                      EvaluationLine, MonthlyReport, MonthlySummary, Notification, Profile, WeeklyDigest)
from ..permissions import allowed_branches
from .helpers import TMP_MEDIA, _jpeg, make_user, setUpModule, tearDownModule  # noqa: F401  (run around the tests)
from .test_claims import ClaimSetup

MCP = Path(__file__).resolve().parents[2] / "mcp_server"


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class ApiPagesTests(ClaimSetup):
    def setUp(self):
        super().setUp()
        self.boss = User.objects.create_superuser("boss", "", "x")
        self.other = Branch.objects.create(name="فرع تاني")
        self.today = timezone.localdate()
        self.nobody = make_user("nobody", "inspector", caps=["report.quality.view"])

    def call(self, fn, *args, user=None, **kw):
        user = user or self.boss
        return fn(allowed_branches(user), *args, user=user, **kw)

    def refused(self, fn, *args, user=None, status=403, **kw):
        with self.assertRaises(ApiError) as cm:
            self.call(fn, *args, user=user or self.nobody, **kw)
        self.assertEqual(cm.exception.status, status)

    def get(self, path, user=None):
        """The answer over HTTP with a key of `user` (allowed to connect)."""
        user = user or self.boss
        Profile.objects.filter(user=user).update(mcp_access=True)
        _, key = ApiToken.issue("test", user)
        self.client.logout()
        return self.client.get("/api/v1/" + path, HTTP_AUTHORIZATION=f"Bearer {key}")

    def test_every_list_answers_over_http(self):
        self.save_visit(ra=0, rb=1)
        Complaint.objects.create(branch=self.branch, date=self.today, type="تأخير", order_time=datetime.time(13, 0))
        for path in ("dashboard", "complaints/dashboard", "team", "substitutes", "monthly-summaries", "errors",
                     "notifications", "claims", "plan", "logins", "periodic", "periodic?kind=monthly", "branches",
                     "approval-settings", "complaints/lists", "people"):
            r = self.get(path)
            self.assertEqual(r.status_code, 200, (path, r.content[:300]))

    def test_dashboard_is_the_pages(self):
        self.save_visit(ra=0, rb=1)
        self.approve(Evaluation.objects.get(date=self.date))
        day = self.date.isoformat()
        d = self.call(api_more.data_dashboard, day, day)
        self.client.force_login(self.boss)
        page = self.client.get(reverse("dashboard"), {"p": "custom", "from": day, "to": day}).context
        self.assertEqual((d["totals"]["avg"], d["totals"]["visits"]), (page["kpi"]["avg"], 1))
        self.assertEqual([r["branch"]["name"] for r in d["branches"]], ["البستان"])
        self.assertEqual([r["branch"]["name"] for r in d["not_visited"]], ["فرع تاني"])
        self.assertEqual({i["full"] for i in d["weakest_items"]}, {self.a.name, self.b.name})
        self.refused(api_more.data_dashboard, branch=self.other.pk, user=self.bm, status=404)
        self.refused(api_more.data_dashboard, report="maintenance")

    def test_complaint_dashboard(self):
        for branch, hour in ((self.branch, 13), (self.branch, 13), (self.other, 20)):
            Complaint.objects.create(branch=branch, date=self.today, type="تأخير", order_time=datetime.time(hour, 5))
        day = self.today.isoformat()
        d = self.call(api_more.data_complaint_dashboard, day, day)
        self.assertEqual((d["totals"]["total"], d["branches"][0]["n"], d["by_time"]["total"]), (3, 2, 3))
        self.assertEqual([h["n"] for h in d["by_time"]["hours"] if h["n"]], [2, 1])   # 1 PM and 8 PM
        self.assertEqual(self.call(api_more.data_complaint_dashboard, day, day, self.other.pk)["totals"]["total"], 1)
        self.refused(api_more.data_complaint_dashboard)
        self.refused(api_more.data_complaint_dashboard, by="x", user=self.boss, status=400)

    def test_a_claim_and_its_photos(self):
        c = self.make_claim()
        photo = ClaimPhoto.objects.create(claim=c, image=_jpeg())
        after = ClaimPhoto.objects.create(claim=c, image=_jpeg(), after=True)
        d = self.get(f"claims/{c.pk}", self.maint).json()
        self.assertEqual((len(d["photos"]), len(d["photos_after_repair"])), (1, 1))
        self.assertTrue(d["photos"][0].endswith(f"/api/v1/claims/photos/{photo.pk}"))
        r = self.get(f"claims/photos/{after.pk}", self.maint)
        self.assertEqual((r.status_code, r["Content-Type"]), (200, "image/jpeg"))
        self.refused(api_more.data_claim, c.pk, lambda p: p.pk)             # without «البلاغات: يشوف»
        self.nobody.profile.caps = ["claim.view"]                           # with it, but on another branch
        self.nobody.profile.save()
        self.nobody.profile.branches.set([self.other])
        stranger = User.objects.get(pk=self.nobody.pk)
        self.refused(api_more.data_claim, c.pk, lambda p: p.pk, user=stranger, status=404)
        self.refused(api_more.claim_photo_for, photo.pk, user=stranger, status=404)

    def test_claims_late_and_the_settings_lists(self):
        c = self.make_claim()
        c.deadline = timezone.now() - datetime.timedelta(hours=1)
        c.save()
        d = self.call(api_more.data_claims, state="late")
        self.assertEqual([r["id"] for r in d["results"]], [c.pk])
        self.assertEqual(len(d["settings"]["staff_problems"]), ClaimStaffProblem.objects.count())
        self.assertIn("maintenance_items_in_reports", self.call(api_more.data_claims))

    def test_team_is_the_people_under_me(self):
        self.save_visit(ra=2, rb=2, date=self.today)
        got = {p["name"] for p in self.call(api_more.data_team, user=self.sector)["results"]}
        self.assertIn("bm", got)
        self.assertNotIn("sec1", got)
        self.refused(api_more.data_team)
        self.refused(api_more.data_team, user=self.bm)   # nobody is under a branch manager

    def test_substitutes_need_only_their_own_permission(self):
        Delegation.objects.create(absent=self.bm, substitute=self.insp, start=self.today, end=self.today)
        self.ops.profile.caps = ["substitutes.view"]   # not «المستخدمين: يشوف»
        self.ops.profile.save()
        ops = User.objects.get(pk=self.ops.pk)
        rows = self.call(api_more.data_substitutes, user=ops)["results"]
        self.assertEqual([(r["absent"], r["substitute"], r["now"]) for r in rows], [("bm", "insp", True)])
        self.refused(api_more.data_people, user=ops)
        self.refused(api_more.data_substitutes)

    def test_errors_open_and_fixed(self):
        AppError.objects.create(key="a", title="ValueError: x", trace="t" * 9000)
        AppError.objects.create(key="b", title="KeyError: y", fixed_at=timezone.now())
        d = self.call(api_more.data_errors)
        self.assertEqual([r["error"] for r in d["results"]], ["ValueError: x"])
        self.assertLess(len(d["results"][0]["details"]), 9000)
        self.assertEqual([r["error"] for r in self.call(api_more.data_errors, True)["results"]], ["KeyError: y"])
        self.refused(api_more.data_errors)

    def test_only_my_own_notifications_and_they_stay_unread(self):
        Notification.objects.all().delete()
        Notification.objects.create(user=self.bm, text="ليك")
        Notification.objects.create(user=self.qm, text="لغيرك")
        d = self.get("notifications?unread=1", self.bm).json()
        self.assertEqual(([r["text"] for r in d["results"]], d["unread"]), (["ليك"], 1))
        self.assertFalse(Notification.objects.get(user=self.bm).read)

    def test_a_critical_item_before_its_report_is_approved(self):
        self.a.critical = True
        self.a.save()
        self.save_visit(ra=0, rb=2)
        line = EvaluationLine.objects.get(item=self.a, critical_sent=True)
        d = self.get(f"critical-items/{line.pk}", self.ops).json()
        self.assertEqual((d["item"], d["rating"]), (self.a.name, 0))
        self.assertEqual(self.get(f"critical-items/photos/{line.photos.first().pk}", self.ops).status_code, 200)
        self.assertEqual(self.get(f"evaluations/{line.evaluation_id}", self.ops).status_code, 404)
        self.refused(api_more.data_critical_item, line.pk, lambda p: p.pk, user=self.bm, status=404)

    def test_monthly_summaries(self):
        MonthlySummary.objects.create(branch=self.branch, month=datetime.date(2026, 5, 1), text="شهر كويس")
        d = self.call(api_more.data_summaries, "2026-05-20")
        self.assertEqual([(r["branch"]["name"], r["text"], r["status"]) for r in d["results"]],
                         [("البستان", "شهر كويس", "draft")])
        self.refused(api_more.data_summaries)

    def test_the_files_open_with_a_key(self):
        week = WeeklyDigest.objects.create(week_start=self.today, summary={})
        week.pdf.save("w.pdf", ContentFile(b"%PDF-w"))
        month = MonthlyReport.objects.create(branch=self.branch, month=self.today.replace(day=1), summary={})
        month.pdf.save("m.pdf", ContentFile(b"%PDF-m"))
        for kind, row in (("weekly", week), ("monthly", month)):
            link = self.get(f"periodic?kind={kind}").json()["results"][0]["pdf"]
            self.assertTrue(link.endswith(f"/api/v1/{kind}/{row.pk}.pdf"))
            r = self.get(f"{kind}/{row.pk}.pdf")
            self.assertEqual((r.status_code, r["Content-Type"]), (200, "application/pdf"))
            self.assertEqual(self.get(f"{kind}/{row.pk}.pdf", self.nobody).status_code, 404)

    def test_a_branchs_place_needs_the_branches_page(self):
        Branch.objects.filter(pk=self.branch.pk).update(latitude=30, longitude=31)
        first = lambda user: next(r for r in self.call(data_branches, user=user)["results"] if r["id"] == self.branch.pk)
        self.assertEqual(first(self.boss)["location"]["latitude"], 30)
        self.nobody.profile.branches.set([self.branch])
        self.assertNotIn("location", first(self.nobody))

    def test_all_of_the_protection_settings(self):
        d = self.call(api_more.data_logins)
        self.assertIn("api_per_minute", {r["key"] for r in d["limits"]})
        self.assertEqual((d["stopped_accounts"], d["country_exceptions"]), ([], []))


@skipUnless(importlib.util.find_spec("mcp"), "needs the packages of mcp_server/requirements.txt")
class RemoteServerTests(ClaimSetup):
    def test_the_server_has_the_tools_of_both_files(self):
        """remote.py and remote_more.py import each other: every tool must be on the one server."""
        import asyncio
        sys.path.insert(0, str(MCP))
        self.addCleanup(sys.path.remove, str(MCP))
        import remote
        names = {t.name for t in asyncio.run(remote.server.list_tools())}
        self.assertLessEqual({"list_evaluations", "get_photo", "dashboard", "get_claim", "list_claims"}, names)
