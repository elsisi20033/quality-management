"""«الإنذار المبكر» (quality/early/): a warning when a branch's rating drops or its complaints rise, told once to the
right people, ended when the branch is back, and every number changed from its settings."""
import datetime
from decimal import Decimal
from importlib import import_module

from django.contrib.auth.models import User
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from .. import alerts, api_more, early
from ..api import ApiError
from ..models import (Branch, Complaint, EarlySettings, EarlyWarning, Evaluation, EvaluationLine, Notification, Role)
from ..permissions import allowed_branches
from .helpers import ApprovalSetup, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class EarlySetup(ApprovalSetup):
    """The branch «البستان» with its people (helpers.ApprovalSetup), plus quick visits and complaints."""

    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()
        # this job is made by hand in ApprovalSetup, without the boxes added since
        for code in ("ops", "sector"):
            r = Role.objects.get(code=code)
            r.caps = [*r.caps, "early.view", "complaint.view"]
            r.save()

    def rate(self, percents, branch=None, status="approved", kind="quality", last=1):
        """Visits with these percentages, a day apart, the last one `last` days ago."""
        for i, pct in enumerate(reversed(percents), last):
            e = Evaluation.objects.create(branch=branch or self.branch, status=status, kind=kind,
                                          date=self.today - datetime.timedelta(days=i))
            EvaluationLine.objects.create(evaluation=e, item_name="بند", max_score=100, rating=pct, out_of=100)

    def complain(self, *days_ago, branch=None, **extra):
        for d in days_ago:
            Complaint.objects.create(date=self.today - datetime.timedelta(days=d), branch=branch or self.branch,
                                     phone="01000000000", channel="Hotline", type="جودة", cause="البرودة",
                                     responsible="الفرع", details="بارد", action="اعتذار", reply="تقبل", **extra)

    def setting(self, **values):
        EarlySettings.objects.filter(pk=EarlySettings.get().pk).update(**values)

    def told(self, user):
        return list(user.notifications.filter(kind="early").values_list("text", flat=True))


class RatingTests(EarlySetup):

    def test_a_drop_is_told_once_to_the_branch_and_its_managers(self):
        self.rate([95, 95, 95, 95, 80, 80])
        w, = early.check()
        self.assertEqual((w.kind, w.report, w.before, w.now), ("score", "quality", 95, 80))
        for user in (self.bm, self.ops, self.qm):
            self.assertEqual(len(self.told(user)), 1, user)
        self.assertIn("البستان", self.told(self.bm)[0])
        self.assertIn("80%", self.told(self.bm)[0])
        self.assertEqual(self.told(self.insp) + self.told(self.sector), [])
        self.assertEqual(early.check(), [])   # still there: nobody is told again
        self.assertEqual(len(self.told(self.bm)), 1)

    def test_no_warning_for_a_small_drop_or_too_few_visits(self):
        self.rate([95, 95, 95, 95, 88, 88])
        other = Branch.objects.create(name="الجديد")
        self.rate([95, 60, 60], other)
        self.assertEqual(early.check(), [])

    def test_visits_not_approved_yet_do_not_count(self):
        self.rate([95, 95, 95, 95, 95, 95], last=3)
        self.rate([40, 40], status="pending")
        self.assertEqual(early.check(), [])
        Evaluation.objects.update(status="approved")
        self.assertEqual(len(early.check()), 1)

    def test_it_ends_when_the_branch_is_back_and_a_quick_return_is_quiet(self):
        self.rate([95, 95, 95, 95, 80, 80])
        w, = early.check()
        self.setting(drop_points=50)   # as if it got better
        early.check()
        w.refresh_from_db()
        self.assertIsNotNone(w.ended_at)
        self.setting(drop_points=10)
        self.assertEqual(early.check(), [])   # the same warning again, within «quiet_days»
        w.refresh_from_db()
        self.assertIsNone(w.ended_at)
        EarlyWarning.objects.update(ended_at=timezone.now() - datetime.timedelta(days=8))
        self.assertEqual(len(early.check()), 1)   # long after: a new one
        self.assertEqual(len(self.told(self.bm)), 2)

    def test_every_number_comes_from_the_settings(self):
        self.rate([95, 95, 95, 95, 88, 88])
        self.setting(drop_points=7)
        self.assertEqual(len(early.check()), 1)
        for off in ({"kinds": ["maintenance"]}, {"kinds": ["quality"], "score_on": False},
                    {"score_on": True, "look_back_days": 3}, {"look_back_days": 90, "base_visits": 5}):
            self.setting(**off)
            early.check()
            self.assertFalse(EarlyWarning.objects.filter(ended_at=None).exists(), off)
        self.setting(base_visits=2, recent_visits=1)
        early.check()
        self.assertFalse(EarlyWarning.objects.filter(ended_at=None).exists())   # 88 after 95 and 88: 3.5 points


class ComplaintTests(EarlySetup):

    def test_more_complaints_than_usual(self):
        self.complain(34, 25, 20, 10)   # one a week
        self.complain(0, 1)
        self.assertEqual(early.check(), [])   # two: under «complaint_min»
        self.complain(6, verified="no")
        self.assertEqual(early.check(), [])   # one that couldn't be verified isn't the branch's
        self.complain(6)
        w, = early.check()
        self.assertEqual((w.kind, w.before, w.now, w.span), ("complaints", 1, 3, 7))
        self.assertEqual(len(self.told(self.bm)), 1)

    def test_a_branch_that_always_has_many_is_not_warned(self):
        self.complain(34, *[d for d in range(7, 35)])   # about seven a week
        self.complain(0, 1, 2, 3, 4, 5, 6, 6)
        self.assertEqual(early.check(), [])
        self.setting(complaint_rise=10)
        self.assertEqual(len(early.check()), 1)

    def test_nothing_until_there_is_a_usual_number(self):
        self.complain(0, 0, 1, 1, 2, 20)   # complaints started being recorded 20 days ago
        self.assertEqual(early.check(), [])
        self.setting(complaint_periods=1)
        self.assertEqual(len(early.check()), 1)
        self.setting(complaints_on=False)
        early.check()
        self.assertFalse(EarlyWarning.objects.filter(ended_at=None).exists())


class TellingTests(EarlySetup):

    def test_many_at_once_become_one_alert(self):
        branches = [Branch.objects.create(name=f"فرع {i}") for i in range(4)]
        for b in branches:
            self.rate([95, 95, 95, 95, 80, 80], b)
        early.check()
        self.assertEqual(len(self.told(self.qm)), 1)
        self.assertIn("فرع 3", self.told(self.qm)[0])
        self.setting(group_over=4)
        EarlyWarning.objects.all().delete()
        Notification.objects.all().delete()
        early.check()
        self.assertEqual(len(self.told(self.qm)), 4)

    def test_who_hears_and_the_text_are_settings(self):
        self.rate([95, 95, 95, 95, 80, 80])
        alerts.save("early.score", True, ["sector"], "راجعوا {الفرع}")
        early.check()
        self.assertEqual(self.told(self.sector), ["راجعوا البستان"])
        self.assertEqual(self.told(self.bm), [])

    def test_someone_without_the_permission_or_the_branch_hears_nothing(self):
        self.bm.profile.caps = ["report.quality.view", "report.quality.capa"]
        self.bm.profile.save()
        away = self.user("away", "branch_manager", [Branch.objects.create(name="بعيد")])
        self.rate([95, 95, 95, 95, 80, 80])
        alerts.save("early.score", True, ["branch", "role:branch_manager"], "{الفرع}")
        early.check()
        self.assertEqual(self.told(self.bm) + self.told(away), [])

    @override_settings(REMINDERS_ENABLED=True)
    def test_checked_every_few_hours_only(self):
        self.rate([95, 95, 95, 95, 80, 80])
        now = timezone.now()
        self.setting(enabled=False)
        early.check_soon(now, background=False)
        self.assertEqual(EarlyWarning.objects.count(), 0)
        self.setting(enabled=True)
        early.check_soon(now, background=False)
        self.assertEqual(EarlyWarning.objects.count(), 1)
        EarlyWarning.objects.all().delete()
        early.check_soon(now + datetime.timedelta(hours=2), background=False)
        self.assertEqual(EarlyWarning.objects.count(), 0)
        early.check_soon(now + datetime.timedelta(hours=3), background=False)
        self.assertEqual(EarlyWarning.objects.count(), 1)


class PageTests(EarlySetup):

    def setUp(self):
        super().setUp()
        self.other = Branch.objects.create(name="المعادي")
        for b in (self.branch, self.other):
            EarlyWarning.objects.create(branch=b, kind="score", report="quality", before=95, now=80, span=2)
        EarlyWarning.objects.create(branch=self.branch, kind="complaints", before=Decimal("1.5"), now=4, span=7)

    def get(self, name, user):
        self.client.force_login(user)
        return self.client.get(reverse(name))

    def test_each_person_sees_their_branches(self):
        for page in ("early_warnings", "dashboard"):
            r = self.get(page, self.qm)
            self.assertContains(r, "الشكاوى: ")
            self.assertEqual(r.content.decode().count("شوف التفاصيل"), 3, page)
            self.assertEqual(self.get(page, self.bm).content.decode().count("شوف التفاصيل"), 2, page)
        self.bm.profile.caps = ["report.quality.view", "early.view"]   # no complaints
        self.bm.profile.save()
        self.assertNotContains(self.get("early_warnings", self.bm), "الشكاوى: ")
        self.bm.profile.caps = ["report.quality.view"]
        self.bm.profile.save()
        self.assertEqual(self.get("early_warnings", self.bm).status_code, 403)
        self.assertNotContains(self.get("dashboard", self.bm), "إنذار مبكر")

    def test_ended_warnings_stay_for_a_while(self):
        EarlyWarning.objects.update(ended_at=timezone.now() - datetime.timedelta(days=5))
        self.assertNotContains(self.get("dashboard", self.qm), "إنذار مبكر")
        self.assertContains(self.get("early_warnings", self.qm), "إنذارات خلصت")
        self.setting(ended_days=4)
        self.assertNotContains(self.get("early_warnings", self.qm), "إنذارات خلصت")

    def test_the_settings_page_saves_and_asks_for_a_new_check(self):
        self.assertEqual(self.get("early_settings", self.bm).status_code, 403)
        self.setting(last_check=timezone.now())
        self.assertContains(self.get("early_settings", self.qm), "تقييم الفرع نزل")
        self.assertContains(self.get("settings", self.qm), reverse("early_settings"))
        s = EarlySettings.get()
        data = {f: getattr(s, f) for f in ("drop_points", "recent_visits", "base_visits", "look_back_days", "kinds",
                                           "complaint_rise", "complaint_days", "complaint_min", "complaint_periods",
                                           "check_hours", "quiet_days", "group_over", "ended_days")}
        data |= {"enabled": "on", "score_on": "on", "drop_points": 4}   # and complaints off
        self.assertRedirects(self.client.post(reverse("early_settings"), data), reverse("early_settings"))
        s = EarlySettings.get()
        self.assertEqual((s.drop_points, s.complaints_on, s.last_check), (4, False, None))
        r = self.client.post(reverse("early_settings"), {**data, "kinds": [], "drop_points": 9})
        self.assertContains(r, "اختار تقرير واحد على الأقل")
        self.assertEqual(EarlySettings.get().drop_points, 4)

    def test_the_api_follows_the_same_permissions(self):
        ask = lambda user: api_more.data_early_warnings(allowed_branches(user), user=user)
        self.assertEqual(len(ask(self.qm)["open"]), 3)
        self.assertIn("settings", ask(self.qm))
        mine = ask(self.bm)
        self.assertEqual({w["branch"]["name"] for w in mine["open"]}, {"البستان"})
        self.assertNotIn("settings", mine)
        self.bm.profile.caps = ["report.quality.view"]
        self.bm.profile.save()
        with self.assertRaises(ApiError):
            ask(User.objects.get(pk=self.bm.pk))

    def test_the_permission_starts_with_who_sees_the_numbers_already(self):
        from django.apps import apps
        rows = {"a": ["report.quality.view"], "b": ["complaint.view"], "c": ["report.visit.view"], "d": ["digest.edit"]}
        for code, caps in rows.items():
            Role.objects.create(code=code, name=code, caps=caps)
        migration = import_module("quality.migrations.0089_early_warnings")
        migration.grant(apps, None)
        got = {code: [c for c in Role.objects.get(code=code).caps if c.startswith("early")] for code in rows}
        self.assertEqual(got, {"a": ["early.view"], "b": ["early.view"], "c": [], "d": ["early.view", "early.edit"]})
