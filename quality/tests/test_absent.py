"""«الحسابات الغايبة» (quality/absent/): who counts as absent, the work stopped at them, who is told and how often, the
list in «فريقي» and the settings."""
import datetime

from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from .. import absent, alerts, api_more
from ..models import (AbsentPerson, AbsentSettings, Claim, ClaimSettings, Delegation, Department, Evaluation,
                      Profile, Role)
from .helpers import ApprovalSetup, make_user, setUpModule, tearDownModule  # noqa: F401  (run around this file's tests)


class AbsentSetup(ApprovalSetup):
    """The people of helpers.ApprovalSetup, all of them in the app today, and a system admin."""

    def setUp(self):
        super().setUp()
        self.now = timezone.now()
        self.boss = User.objects.create_superuser("boss", "", "x")
        for user in User.objects.all():
            self.opened(user, 0)
        with_team = Role.objects.get(code="ops")
        with_team.caps = [*with_team.caps, "team.view"]
        with_team.save()

    def opened(self, user, days_ago):
        """`user` last opened the app this many days ago (None = never; the account is a month old)."""
        when = None if days_ago is None else self.now - datetime.timedelta(days=days_ago)
        User.objects.filter(pk=user.pk).update(date_joined=self.now - datetime.timedelta(days=30))
        Profile.objects.update_or_create(user=user, defaults={"last_opened": when})

    def setting(self, **values):
        AbsentSettings.objects.filter(pk=AbsentSettings.get().pk).update(**values)

    def waiting_report(self, late=True):
        """A report waiting for the branch manager's corrective action."""
        deadline = self.now + datetime.timedelta(hours=-1 if late else 5)
        return Evaluation.objects.create(branch=self.branch, status="capa", date=timezone.localdate(),
                                         created_by=self.insp, deadline=deadline)

    def told(self, user):
        return list(user.notifications.filter(kind="absent").values_list("text", flat=True))

    def names(self, now=None):
        return {r.user.username for r in absent.check(now)}


class WhoIsAbsentTests(AbsentSetup):

    def test_nobody_absent(self):
        self.assertEqual(self.names(), set())

    def test_absent_after_the_days_of_the_settings(self):
        self.opened(self.bm, 4)
        self.assertEqual(self.names(), {self.bm.username})
        self.setting(days=5)
        self.assertEqual(self.names(), set())

    def test_someone_who_never_opened_it_counts_from_the_day_the_account_was_made(self):
        self.opened(self.bm, None)
        self.assertEqual(self.names(), {self.bm.username})
        User.objects.filter(pk=self.bm.pk).update(date_joined=self.now)
        self.assertEqual(self.names(), set())

    def test_leave_with_a_substitute_and_skipped_jobs_do_not_count(self):
        self.opened(self.bm, 10)
        today = timezone.localdate()
        leave = Delegation.objects.create(absent=self.bm, substitute=self.ops, start=today - datetime.timedelta(days=10),
                                          end=today - datetime.timedelta(days=1))   # back since yesterday
        self.assertEqual(self.names(), set())
        leave.delete()
        self.assertEqual(self.names(), {self.bm.username})
        self.setting(skip_jobs=[self.bm.profile.role])
        self.assertEqual(self.names(), set())

    def test_opening_a_page_counts_and_signing_out_does_not_forget_it(self):
        self.opened(self.bm, 10)
        absent.check()
        self.client.force_login(self.bm)
        self.client.get(reverse("notifications"))
        self.client.post(reverse("logout"))
        self.bm.profile.refresh_from_db()
        self.assertIsNone(self.bm.profile.last_seen)
        self.assertIsNotNone(self.bm.profile.last_opened)
        self.assertEqual(absent.visible(self.boss), [])   # gone from the list before the next check
        self.assertEqual(self.names(), set())
        self.assertFalse(AbsentPerson.objects.exists())


class StoppedWorkTests(AbsentSetup):

    def test_reports_waiting_for_an_absent_branch_manager(self):
        self.waiting_report()
        self.opened(self.bm, 4)
        row, = absent.check()
        self.assertEqual((row.reports, row.claims, row.items, row.late), (1, 0, 0, 1))

    def test_work_a_colleague_can_do_is_not_stopped(self):
        self.waiting_report()
        self.opened(self.bm, 4)
        colleague = make_user("colleague", self.bm.profile.role)
        colleague.profile.branches.set([self.branch])
        self.opened(colleague, 0)
        row, = absent.check()
        self.assertEqual(row.work, 0)
        self.opened(colleague, 9)   # both absent: it is stopped at both
        self.assertEqual([r.reports for r in absent.check()], [1, 1])

    def test_claims_waiting_for_an_absent_department(self):
        dept = Department.objects.create(name="قسم الصيانة للتجربة")
        Role.objects.create(code="fixer", name="فني الصيانة", department=dept,
                            caps=["claim.view", "claim_work.edit", "view_all"])
        fixer = make_user("fixer", "fixer")
        self.opened(fixer, 4)
        ClaimSettings.objects.filter(pk=ClaimSettings.get().pk).update(department=dept)
        for state in ("new", "parts", "closed"):
            Claim.objects.create(branch=self.branch, equipment="تلاجة", problem="عطلانة", state=state,
                                 opened_by=self.bm, deadline=self.now - datetime.timedelta(hours=1))
        row, = absent.check()
        self.assertEqual((row.claims, row.late), (2, 2))


class TellingTests(AbsentSetup):

    def test_the_manager_and_the_admins_are_told_once_then_reminded(self):
        self.waiting_report()
        self.opened(self.bm, 4)
        absent.check()
        absent.check()
        for user in (self.ops, self.boss):
            self.assertEqual(len(self.told(user)), 1, user)
        self.assertIn("تقارير \u20661\u2069", self.told(self.ops)[0])
        self.assertEqual(self.ops.notifications.get(kind="absent").url, reverse("team") + "#absent")
        self.assertEqual(self.told(self.bm) + self.told(self.insp), [])
        absent.check(self.now + datetime.timedelta(days=2))
        self.assertEqual(len(self.told(self.ops)), 1)

    def test_reminded_after_the_days_of_the_settings_or_never(self):
        self.setting(skip_jobs=[code for code in Role.objects.values_list("code", flat=True)
                                if code != self.bm.profile.role])   # only the branch manager is followed
        self.waiting_report()
        self.opened(self.bm, 4)
        absent.check(self.now)
        self.setting(repeat_days=0)
        absent.check(self.now + datetime.timedelta(days=30))
        self.assertEqual(len(self.told(self.ops)), 1)
        self.setting(repeat_days=2)
        absent.check(self.now + datetime.timedelta(days=30))
        self.assertEqual(len(self.told(self.ops)), 2)

    def test_no_alert_without_stopped_work_unless_the_settings_want_it(self):
        self.opened(self.bm, 4)
        absent.check()
        self.assertEqual(self.told(self.ops), [])
        self.setting(only_with_work=False)
        absent.check()
        self.assertEqual(len(self.told(self.ops)), 1)

    def test_many_absent_people_make_one_alert(self):
        self.setting(only_with_work=False)
        self.opened(self.bm, 4)
        self.opened(self.insp, 4)
        absent.check()
        self.assertEqual(len(self.told(self.boss)), 1)
        self.assertIn("\u20662\u2069 حسابات", self.told(self.boss)[0])

    def test_who_is_told_changes_from_the_alert_settings(self):
        self.waiting_report()
        self.opened(self.bm, 4)
        alerts.save("absent.one", True, ["role:quality_manager"], alerts.registry.alert("absent.one").text)
        absent.check()
        self.assertEqual([len(self.told(u)) for u in (self.qm, self.ops, self.boss)], [1, 0, 0])


class PagesTests(AbsentSetup):

    def test_the_list_shows_to_whoever_is_above_them(self):
        self.waiting_report()
        self.opened(self.bm, 4)
        absent.check()
        self.assertEqual([r.user for r in absent.visible(self.boss)], [self.bm])
        self.assertEqual([r.user for r in absent.visible(self.ops)], [self.bm])
        self.assertEqual(absent.visible(self.insp), [])
        self.client.force_login(self.ops)
        self.assertContains(self.client.get(reverse("team")), 'id="absent"')
        self.setting(enabled=False)
        self.assertNotContains(self.client.get(reverse("team")), 'id="absent"')

    def test_the_api_gives_the_list_too(self):
        self.opened(self.bm, 4)
        absent.check()
        data = api_more.data_team(None, user=self.ops)
        self.assertEqual([r["id"] for r in data["absent"]], [self.bm.pk])
        self.assertNotIn("absent_settings", data)

    def test_the_settings_page_saves_and_asks_for_a_new_check(self):
        self.setting(last_check=self.now)
        self.client.force_login(self.boss)
        self.assertContains(self.client.get(reverse("absent_settings")), "حساب مابيفتحش البرنامج")
        self.client.post(reverse("absent_settings"), {"enabled": "on", "days": 6, "repeat_days": 3, "check_hours": 2})
        s = AbsentSettings.get()
        self.assertEqual((s.days, s.only_with_work, s.repeat_days, s.skip_jobs, s.last_check), (6, False, 3, [], None))
        self.client.force_login(self.bm)
        self.assertEqual(self.client.get(reverse("absent_settings")).status_code, 403)

    def test_checked_once_every_few_hours_and_not_when_switched_off(self):
        self.opened(self.bm, 4)
        self.setting(enabled=False)
        with self.settings(REMINDERS_ENABLED=True):
            absent.check_soon(self.now, background=False)
            self.assertFalse(AbsentPerson.objects.exists())
            self.setting(enabled=True)
            absent.check_soon(self.now, background=False)
            self.assertTrue(AbsentPerson.objects.exists())
            AbsentPerson.objects.all().delete()
            absent.check_soon(self.now + datetime.timedelta(hours=1), background=False)
            self.assertFalse(AbsentPerson.objects.exists())
