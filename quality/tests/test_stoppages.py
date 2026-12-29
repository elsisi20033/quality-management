"""«توقف العمل» (quality/stoppages/): when a branch or the call centre stopped, for how long and why; who may see and write
each one; and everything about it is changed from its settings."""
import datetime

from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from .. import alerts, api_more
from ..api import ApiError
from ..models import Branch, DeletedRecord, Notification, Role, Stoppage, StoppageReason, StoppageSettings
from ..permissions import allowed_branches, forget_roles
from .helpers import ApprovalSetup, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class StoppageSetup(ApprovalSetup):
    """The branch «البستان» with its manager, another branch, and somebody of the call centre."""

    def setUp(self):
        super().setUp()
        self.other = Branch.objects.create(name="الشاطئ")
        self.power = StoppageReason.objects.get(name="قطع كهرباء")
        self.something = StoppageReason.objects.get(name="سبب تاني")
        both = [f"{part}.{action}" for part in ("stoppage", "stoppage_centre") for action in ("view", "edit")]
        Role.objects.create(code="calls", name="كول سنتر", parent=Role.objects.get(code="admin"), caps=["view_all", *both])
        for code, caps in (("branch_manager", ["stoppage.view", "stoppage.edit"]), ("inspector", []),
                           ("quality_manager", ["stoppage_settings.edit"])):
            role = Role.objects.get(code=code)
            role.caps = [cap for cap in role.caps if not cap.startswith("stoppage")] + caps
            role.save()
        forget_roles()
        self.agent = self.user("agent", "calls")
        self.now = timezone.now().replace(second=0, microsecond=0)

    def ago(self, **length):
        return self.now - datetime.timedelta(**length)

    def data(self, place=None, reason=None, start=None, end=None, note=""):
        written = lambda at: f"{timezone.localtime(at):%Y-%m-%dT%H:%M}" if at else ""
        place = place or self.branch
        return {"place": getattr(place, "pk", place), "reason": reason.pk if reason else "", "note": note,
                "started_at": written(start), "ended_at": written(end)}

    def add(self, who=None, **data):
        self.client.force_login(who or self.bm)
        return self.client.post(reverse("stoppage_add"), self.data(**data), follow=True)

    def edit(self, one, who=None, **data):
        self.client.force_login(who or self.bm)
        return self.client.post(reverse("stoppage_edit", args=[one.pk]), self.data(**data), follow=True)

    def back(self, one, who=None):
        self.client.force_login(who or self.bm)
        return self.client.post(reverse("stoppage_back", args=[one.pk]), follow=True)

    def setting(self, **values):
        StoppageSettings.objects.filter(pk=StoppageSettings.get().pk).update(**values)


class WritingTests(StoppageSetup):
    def test_it_stops_then_works_again_and_the_time_is_kept(self):
        self.add(reason=self.power, start=self.ago(hours=1, minutes=23))
        one = Stoppage.objects.get()
        self.assertEqual((one.branch, one.reason_name, one.created_by, one.ended_at), (self.branch, "قطع كهرباء", self.bm, None))
        self.assertEqual(self.client.get(reverse("stoppages")).context["open"].get(), one)
        self.back(one)
        one.refresh_from_db()
        self.assertEqual(one.ended_by, self.bm)
        self.assertIn(one.seconds() // 60, (83, 84))   # 84: the minute turned while the test ran
        ended = one.ended_at
        self.back(one)   # a second press changes nothing
        one.refresh_from_db()
        self.assertEqual(one.ended_at, ended)

    def test_the_call_centre_has_its_own(self):
        self.add(self.agent, place="centre", reason=self.power)
        self.assertIsNone(Stoppage.objects.get().branch)
        self.assertContains(self.client.get(reverse("stoppages")), "الكول سنتر")

    def test_no_start_is_now(self):
        self.add()
        self.assertLess(timezone.now() - Stoppage.objects.get().started_at, datetime.timedelta(minutes=2))

    def test_one_already_over_is_written_with_both_times(self):
        self.add(reason=self.power, start=self.ago(days=2), end=self.ago(days=2, hours=-3))
        self.assertEqual(Stoppage.objects.get().seconds(), 3 * 3600)
        self.assertFalse(Notification.objects.filter(kind="stoppages").exists())

    def test_the_reason_may_come_later_but_before_the_end(self):
        self.add(start=self.ago(hours=1))
        one = Stoppage.objects.get()
        self.assertRedirects(self.back(one), reverse("stoppage_edit", args=[one.pk]))
        one.refresh_from_db()
        self.assertIsNone(one.ended_at)
        self.edit(one, start=self.ago(hours=1), end=self.now)
        one.refresh_from_db()
        self.assertIsNone(one.ended_at)
        self.edit(one, start=self.ago(hours=1), end=self.now, reason=self.power)
        one.refresh_from_db()
        self.assertEqual((one.ended_at, one.reason_name, one.ended_by), (self.now, "قطع كهرباء", self.bm))

    def test_wrong_times_and_places_save_nothing(self):
        for wrong in ({"start": self.now + datetime.timedelta(hours=1)}, {"start": self.ago(days=30)},
                      {"start": self.ago(hours=1), "end": self.ago(hours=2), "reason": self.power},
                      {"place": self.other}, {"place": "centre"}, {"place": "x"},
                      {"reason": self.something}):   # it needs its details
            self.assertTrue(self.add(**wrong).context["form"].errors, wrong)
        self.assertFalse(Stoppage.objects.exists())
        self.add(reason=self.something, note="ماسورة ضربت")
        self.assertEqual(Stoppage.objects.get().note, "ماسورة ضربت")

    def test_two_stoppages_of_a_place_never_cover_the_same_time(self):
        self.add(reason=self.power, start=self.ago(hours=5), end=self.ago(hours=3))
        self.add(reason=self.power, start=self.ago(hours=4), end=self.ago(hours=2))
        self.add(start=self.ago(hours=6))   # still open: it covers the one there
        self.assertEqual(Stoppage.objects.count(), 1)
        self.add(start=self.ago(hours=3))   # right after it
        self.add()                          # one is open already
        self.assertEqual(Stoppage.objects.count(), 2)
        self.add(self.agent, place=self.other)
        self.add(self.agent, place="centre")
        self.add(self.agent, place="centre")
        self.assertEqual(Stoppage.objects.count(), 4)

    def test_the_database_keeps_one_open_for_a_place(self):
        for branch in (None, self.branch):
            Stoppage.objects.create(branch=branch, started_at=self.now)
            with self.assertRaises(IntegrityError), transaction.atomic():
                Stoppage.objects.create(branch=branch, started_at=self.now)

    def test_a_reason_deleted_later_stays_on_the_old_ones(self):
        self.add(reason=self.power, start=self.ago(hours=2))
        self.power.delete()
        one = Stoppage.objects.get()
        self.edit(one, start=self.ago(hours=2), end=self.ago(hours=1))
        one.refresh_from_db()
        self.assertEqual((one.reason_name, one.seconds()), ("قطع كهرباء", 3600))


class PermissionTests(StoppageSetup):
    def test_each_sees_and_changes_only_what_is_theirs(self):
        for branch in (self.branch, self.other, None):
            Stoppage.objects.create(branch=branch, started_at=self.now)
        shown = lambda: {one.branch for one in self.client.get(reverse("stoppages")).context["open"]}
        self.client.force_login(self.bm)
        self.assertEqual(shown(), {self.branch})
        self.client.force_login(self.agent)
        self.assertEqual(shown(), {self.branch, self.other, None})
        for one in Stoppage.objects.exclude(branch=self.branch):
            self.assertEqual(self.back(one).status_code, 404)
            self.assertEqual(self.edit(one).status_code, 404)
        self.client.force_login(self.insp)
        self.assertEqual(self.client.get(reverse("stoppages")).status_code, 403)
        self.assertEqual(self.add(self.insp).status_code, 403)
        self.assertNotContains(self.client.get(reverse("help")), 'data-key="stoppages"')
        self.client.force_login(self.bm)
        self.assertContains(self.client.get(reverse("help")), 'data-key="stoppages"')

    def test_who_only_sees_has_no_form_and_no_buttons(self):
        role = Role.objects.get(code="calls")
        role.caps = ["view_all", "stoppage.view", "stoppage_centre.view"]
        role.save()
        forget_roles()
        one = Stoppage.objects.create(started_at=self.now)
        self.client.force_login(self.agent)
        page = self.client.get(reverse("stoppages"))
        self.assertIsNone(page.context["form"])
        self.assertNotContains(page, reverse("stoppage_back", args=[one.pk]))
        self.assertEqual(self.back(one, self.agent).status_code, 403)

    def test_a_mistake_is_deleted_and_can_be_restored(self):
        self.add(reason=self.power)
        one = Stoppage.objects.get()
        self.assertEqual(self.client.post(reverse("stoppage_delete", args=[one.pk])).status_code, 403)
        self.client.force_login(self.user("boss", "admin"))
        self.client.post(reverse("stoppage_delete", args=[one.pk]))
        self.assertFalse(Stoppage.objects.exists())
        self.assertTrue(DeletedRecord.objects.filter(model="توقف عن العمل").exists())
        self.client.post(reverse("undo"))
        self.assertEqual(Stoppage.objects.get().reason, self.power)


class AlertTests(StoppageSetup):
    def told(self):
        return set(Notification.objects.filter(kind="stoppages").values_list("user__username", flat=True))

    def test_whoever_sees_the_place_is_told_both_times(self):
        self.add(reason=self.power)
        self.assertEqual(self.told(), {"agent"})   # not who wrote it
        self.assertIn("قطع كهرباء", self.agent.notifications.get().text)
        self.back(Stoppage.objects.get())
        self.assertIn("رجع يشتغل", self.agent.notifications.first().text)

    def test_the_call_centres_goes_only_to_who_sees_it(self):
        self.add(self.agent, place="centre")
        self.assertEqual(self.told(), set())

    def test_switched_off(self):
        alerts.save("stoppages.started", False, ["see"], "")
        self.add()
        self.assertEqual(self.told(), set())


class BarTests(StoppageSetup):
    """The bar on top of every page: as the one of the products that ran out."""

    def setUp(self):
        super().setUp()
        for code in ("calls", "branch_manager"):
            role = Role.objects.get(code=code)
            role.caps = sorted({*role.caps, "stoppage_bar.view"})
            role.save()
        forget_roles()

    def bar(self, who=None):
        self.client.force_login(who or self.agent)
        return self.client.get(reverse("stoppage_bar"))

    def test_it_shows_on_every_page_until_the_place_works_again(self):
        self.add(reason=self.power)
        self.client.force_login(self.agent)
        for page in ("help", "notifications"):
            self.assertContains(self.client.get(reverse(page)), "قطع كهرباء")
        self.assertContains(self.bar(), self.branch.name)
        self.back(Stoppage.objects.get())
        self.assertEqual(self.bar().content.strip(), b"")

    def test_each_sees_only_their_places_and_only_with_the_permission(self):
        self.add(self.agent, place="centre")
        self.assertContains(self.bar(), "السبب لسه مش معروف")
        self.assertEqual(self.bar(self.bm).content.strip(), b"")
        self.assertEqual(self.bar(self.insp).status_code, 403)

    def test_hidden_until_another_place_stops(self):
        self.add(reason=self.power)
        self.client.force_login(self.agent)
        self.client.cookies["stop_hidden"] = self.bar().context["bar"]["key"]
        self.assertContains(self.bar(), "out-bar is-hidden")
        Stoppage.objects.create(started_at=self.now)
        self.assertNotContains(self.bar(), "is-hidden")

    def test_the_settings_change_it(self):
        self.add(reason=self.power)
        self.setting(bar_title="مقفول دلوقتي", can_hide=False, refresh_seconds=40)
        self.assertContains(self.bar(), "مقفول دلوقتي")
        self.assertNotContains(self.bar(), "data-out-hide")
        self.assertContains(self.client.get(reverse("help")), 'data-seconds="40"')
        self.setting(bar_on=False)
        self.assertEqual(self.bar().content.strip(), b"")
        self.assertNotContains(self.client.get(reverse("help")), "stoppageBar")


class LogTests(StoppageSetup):
    def setUp(self):
        super().setUp()
        for branch, reason, days, hours in ((self.branch, self.power, 1, 2), (self.other, self.power, 2, 1),
                                            (None, self.something, 3, 5), (self.branch, self.power, 60, 9)):
            start = self.ago(days=days)
            Stoppage.objects.create(branch=branch, reason=reason, reason_name=reason.name, started_at=start,
                                    ended_at=start + datetime.timedelta(hours=hours))
        self.client.force_login(self.agent)

    def page(self, **query):
        return self.client.get(reverse("stoppages"), query).context

    def test_filters_and_totals(self):
        page = self.page()
        self.assertEqual((page["count"], page["seconds"]), (3, 8 * 3600))
        places, reasons = (rows for _, rows in page["totals_shown"])
        self.assertEqual([(row["name"], row["seconds"] // 3600) for row in places],
                         [("الكول سنتر", 5), ("البستان", 2), ("الشاطئ", 1)])
        self.assertEqual([(row["name"], row["count"]) for row in reasons], [("سبب تاني", 1), ("قطع كهرباء", 2)])
        self.assertEqual(self.page(place="centre")["count"], 1)
        self.assertEqual(self.page(place=self.branch.pk)["count"], 1)
        self.assertEqual(self.page(reason=self.power.pk)["count"], 2)
        self.assertEqual(self.page(**{"from": str(self.ago(days=90).date())})["count"], 4)

    def test_the_api(self):
        ask = lambda user, **query: api_more.data_stoppages(allowed_branches(user), user=user, **query)
        self.assertEqual(ask(self.agent)["count"], 3)
        self.assertEqual(ask(self.agent, place="centre")["results"][0]["minutes"], 300)
        self.assertEqual([row["name"] for row in ask(self.bm)["places"]], ["البستان"])
        for user, query in ((self.insp, {}), (self.agent, {"place": "x"})):
            with self.assertRaises(ApiError):
                ask(user, **query)


class SettingsTests(StoppageSetup):
    def post(self, **data):
        self.client.force_login(self.qm)
        return self.client.post(reverse("stoppage_settings"), data, follow=True)

    def test_the_reasons_change(self):
        self.post(action="add", name="حريق", needs_note="1")
        fire = StoppageReason.objects.get(name="حريق")
        self.assertTrue(fire.needs_note and fire.active)
        self.post(action="save", pk=fire.pk, name="حريقة", order="1")   # not active any more
        self.client.force_login(self.bm)
        offered = self.client.get(reverse("stoppages")).context["form"].fields["reason"].queryset
        self.assertNotIn(fire, offered)
        self.assertIn(self.power, offered)
        self.post(action="delete", pk=fire.pk)
        self.assertFalse(StoppageReason.objects.filter(pk=fire.pk).exists())

    def test_the_settings_change_the_page(self):
        values = {"enabled": "on", "bar_title": "واقف", "refresh_seconds": 15, "centre_name": "خدمة العملاء", "back_days": 60, "page_days": 3}   # the reason isn't needed
        self.post(**values)
        self.add(start=self.ago(days=30), end=self.ago(days=29))
        self.assertEqual(Stoppage.objects.count(), 1)
        self.client.force_login(self.agent)
        page = self.client.get(reverse("stoppages"))
        self.assertContains(page, "خدمة العملاء")
        self.assertEqual((page.context["end"] - page.context["start"]).days, 2)
        del values["enabled"]
        self.post(**values)
        self.add()
        self.assertEqual(Stoppage.objects.count(), 1)

    def test_only_with_the_permission(self):
        self.client.force_login(self.agent)
        self.assertEqual(self.client.get(reverse("stoppage_settings")).status_code, 403)


class StartingPermissionTests(ApprovalSetup):
    def test_who_starts_with_it(self):
        having = lambda cap: {role.code for role in Role.objects.all() if cap in role.caps}
        self.assertIn("branch_manager", having("stoppage.edit"))
        self.assertNotIn("inspector", having("stoppage.view"))
        self.assertIn("viewer", having("stoppage_centre.view"))
        self.assertNotIn("viewer", having("stoppage.edit"))
        self.assertNotIn("branch_manager", having("stoppage_centre.view"))
        self.assertEqual(having("stoppage_bar.view"), having("stoppage.view") | having("stoppage_centre.view"))
