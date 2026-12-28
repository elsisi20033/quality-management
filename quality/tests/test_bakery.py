"""«أوردرات العيش» (quality/bakery/): the fixed schedule and what the branches ask for, nothing changes after an order's
deadline, the bakery is told once how much to make, and all of it is changed from the settings."""
import datetime
from importlib import import_module
from unittest import mock

from django.apps import apps
from django.urls import reverse
from django.utils import timezone

from .. import alerts, api_more
from ..api import ApiError
from ..bakery import close_due, remind_due, slot_times, time_words
from ..bakery.make_page import sheet_for
from ..bakery.sheet import sheet
from ..bakery.slots import coming, slots_of_days
from ..models import (AlertSetting, BakeryBatch, BakeryRound, BakerySettings, Branch, BreadOrder, BreadStanding, BreadType,
                      DeletedRecord, Notification, Role)
from ..permissions import allowed_branches, can, forget_roles
from .helpers import ApprovalSetup, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

DAY = datetime.date(2026, 12, 28)


def at(hour, minute=0, day=DAY):
    return timezone.make_aware(datetime.datetime.combine(day, datetime.time(hour, minute)))


EVENING = at(20, day=DAY - datetime.timedelta(days=1))   # the evening before DAY


def plain(text):
    """Without the marks that keep a number in one piece."""
    return text.replace("\u2068", "").replace("\u2069", "")


class BakerySetup(ApprovalSetup):
    """Two branches («البستان» with its manager), someone of the bakery, and a schedule for 6 in the morning. The clock
    stands at the evening before, 20:00, until a test moves it."""

    def setUp(self):
        super().setUp()
        self.other = Branch.objects.create(name="الشاطئ")
        self.shami, self.whole = BreadType.objects.order_by("order")
        self.six, self.three_pm = [BakeryRound.objects.get(time=datetime.time(hour)) for hour in (6, 15)]
        for branch, quantity in ((self.branch, 100), (self.other, 150)):
            self.standing(self.six, branch, quantity)
        Role.objects.create(code="baker", name="مسؤول الفرن", parent=Role.objects.get(code="admin"), caps=["bread_make.view"])
        Role.objects.filter(code="branch_manager").update(caps=["bread_order.view", "bread_order.edit"])
        forget_roles()
        self.baker = self.user("baker", "baker")
        self.boss = self.user("boss", "admin")
        self.clock(EVENING)

    def standing(self, bakery_round, branch, quantity):
        """The same quantity of «شامي» on every day of the week."""
        for day in range(7):
            BreadStanding.objects.create(round=bakery_round, branch=branch, bread=self.shami, weekday=day, quantity=quantity)

    def clock(self, now):
        """From here on it is `now`. Signed in again, because a session made at another time may be over."""
        if hasattr(self, "moved"):
            self.moved.stop()
        self.moved = mock.patch("django.utils.timezone.now", return_value=now)
        self.moved.start()
        self.addCleanup(self.moved.stop)

    def key(self, bakery_round, day=DAY):
        return f"r{bakery_round.pk}-{day}"

    def ask(self, bakery_round, shami, whole="0", who=None, branch=None, day=DAY):
        self.client.force_login(who or self.bm)
        return self.client.post(reverse("bakery_save"), {
            "branch": (branch or self.branch).pk, "order": self.key(bakery_round, day),
            f"q_{self.shami.pk}": shami, f"q_{self.whole.pk}": whole}, follow=True)

    def quantities(self, bakery_round):
        """{branch: [quantities]} of this order on DAY, as the bakery sees it."""
        one = next(o for o in sheet_for(self.baker, DAY) if o["slot"].round == bakery_round)
        return {row["branch"].name: [cell["quantity"] for cell in row["cells"]] for row in one["rows"]}


class TimeTests(BakerySetup):
    def times(self, time, deadline):
        found = slot_times(BakeryRound(time=datetime.time(time), deadline=datetime.time(deadline)), DAY, datetime.time(5))
        return [f"{timezone.localtime(moment):%d %H}" for moment in found]

    def test_the_deadline_is_the_last_one_before_the_delivery(self):
        self.assertEqual(self.times(6, 1), ["28 06", "28 01"])
        self.assertEqual(self.times(6, 22), ["28 06", "27 22"])      # the evening before
        self.assertEqual(self.times(0, 19), ["29 00", "28 19"])      # midnight is the end of the day

    def test_words(self):
        words = [plain(time_words(datetime.time(*t))) for t in ((6,), (12,), (15,), (18,), (21, 30), (0,), (1,))]
        self.assertEqual(words, ["6 صباحا", "12 ظهرا", "3 عصرا", "6 مساء", "9:30 مساء", "12 ليلا", "1 فجرا"])

    def test_every_order_of_the_day_shows_once(self):
        found = [plain(time_words(slot.deliver_at)) for slot in coming(EVENING)]
        self.assertEqual(found, ["9 مساء", "12 ليلا", "6 صباحا", "9 صباحا", "12 ظهرا", "3 عصرا", "6 مساء"])


class OrderTests(BakerySetup):
    def test_the_schedule_goes_by_itself_and_a_branch_changes_its_own(self):
        self.assertEqual(self.quantities(self.six), {"البستان": [100, 0], "الشاطئ": [150, 0]})
        self.assertContains(self.ask(self.six, "80", "٢٠"), "اتحفظ أوردر")   # Arabic digits too
        self.assertEqual(self.quantities(self.six), {"البستان": [80, 20], "الشاطئ": [150, 0]})
        order = BreadOrder.objects.get()
        self.assertEqual((order.saved_by, order.lines.get(bread=self.shami).standing), (self.bm, 100))
        self.ask(self.six, "120")
        self.assertEqual(self.quantities(self.six)["البستان"], [120, 0])

    def test_an_order_without_a_schedule_has_only_what_is_asked_for(self):
        self.standing(self.three_pm, self.branch, 500)
        self.assertEqual(sheet_for(self.baker, DAY)[0]["slot"].round, self.six)
        self.ask(self.three_pm, "30")
        self.assertEqual(self.quantities(self.three_pm), {"البستان": [30, 0], "الشاطئ": [0, 0]})

    def test_nothing_changes_after_the_deadline(self):
        self.ask(self.six, "80")
        self.clock(at(0, 59))
        self.ask(self.six, "90")
        self.assertEqual(self.quantities(self.six)["البستان"], [90, 0])
        self.clock(at(1))   # the clock's round hasn't closed it yet: the time alone is enough
        for who in (self.bm, self.boss):
            self.assertContains(self.ask(self.six, "10", who=who), "ومينفعش يتعدل")
        self.assertEqual(self.quantities(self.six)["البستان"], [90, 0])
        page = self.client.get(reverse("bakery"))
        self.assertNotContains(page, f'value="{self.key(self.six)}"')
        self.assertContains(page, f'value="{self.key(self.three_pm)}"')

    def test_what_is_wrong_or_not_allowed_saves_nothing(self):
        for wrong in ("-5", "abc", "5001", "9" * 30):
            self.assertContains(self.ask(self.six, wrong), "متحفظش حاجة")
        self.ask(self.six, "10", branch=self.other)                             # not this manager's branch
        self.ask(self.six, "10", day=DAY + datetime.timedelta(days=5))          # too far ahead
        self.assertEqual(self.ask(self.six, "10", who=self.baker).status_code, 403)
        self.assertEqual(BreadOrder.objects.count(), 0)

    def test_the_main_menu_has_a_link_for_whoever_opens_it(self):
        for who, sees in ((self.boss, True), (self.baker, True), (self.bm, True), (self.user("x_none", "inspector"), False)):
            self.client.force_login(who)
            nav = self.client.get(reverse("help")).content.decode().split('<nav class="nav">')[1].split("</nav>")[0]
            self.assertEqual('data-key="bakery"' in nav, sees, who.username)

    def test_who_sees_what(self):
        self.client.force_login(self.bm)
        page = self.client.get(reverse("bakery_make"), {"day": DAY})
        self.assertContains(page, "البستان")
        self.assertNotContains(page, "الشاطئ")
        self.client.force_login(self.baker)
        self.assertContains(self.client.get(reverse("bakery"), follow=True), "الشاطئ")   # sent to the bakery's page
        self.client.force_login(self.insp)
        for name in ("bakery", "bakery_make", "bakery_settings", "bakery_schedule"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 403)


class ClosingTests(BakerySetup):
    def notes_of(self, user):
        return [plain(text) for text in user.notifications.values_list("text", flat=True)]

    def test_the_bakery_is_told_once_at_the_deadline(self):
        self.ask(self.six, "80", "20")
        close_due(at(0, 59))
        self.assertEqual(self.notes_of(self.baker), [])
        self.clock(at(1))
        close_due()
        close_due(at(1, 1))
        self.assertEqual(self.notes_of(self.baker),
                         ["🍞 أوردر 6 صباحا (النهارده) اتقفل. المطلوب إنتاجه: 230 رغيف شامي، 20 رغيف حبة كاملة. "
                          "تقرير PDF بكمية كل فرع جاهز."])
        self.assertFalse(Notification.objects.exclude(user=self.baker).exists())
        note = self.baker.notifications.get()
        self.assertEqual(note.kind, "bakery")
        self.client.force_login(self.baker)
        self.assertEqual(note.url, reverse("bakery_pdf", args=[BakeryBatch.objects.get(round=self.six).pk]))
        page = self.client.get(reverse("bakery_make"), {"day": DAY})
        self.assertContains(page, note.url)
        self.assertContains(page, f'id="{self.key(self.six)}"')
        self.assertContains(page, "بدل")   # the branch asked for less than its schedule

    def pdf_html(self, who):
        """The answer for the PDF of the six o'clock order, with the page it is made from instead of the file."""
        self.client.force_login(who)
        with mock.patch("quality.pdf.make", side_effect=lambda html, base: html.encode()):
            return self.client.get(reverse("bakery_pdf", args=[BakeryBatch.objects.get(round=self.six).pk]))

    def test_the_pdf_has_every_branch_and_the_total(self):
        self.ask(self.six, "80", "20")
        self.assertEqual(self.pdf_html(self.baker).status_code, 404)   # still open: the numbers may change
        self.clock(at(1))
        close_due()
        self.shami.delete()   # what was closed stays in it
        page = self.pdf_html(self.baker)
        self.assertEqual(page["Content-Type"], "application/pdf")
        for text in ("البستان", "الشاطئ", "شامي", ">80<", ">150<", ">230<"):
            self.assertContains(page, text)
        self.assertEqual(self.pdf_html(self.bm).status_code, 403)

    def test_the_alert_opens_the_page_when_the_pdf_is_switched_off(self):
        BakerySettings.objects.filter(pk=BakerySettings.get().pk).update(alert_pdf=False)
        self.clock(at(1))
        close_due()
        self.assertIn(reverse("bakery_make") + "?day=", self.baker.notifications.get().url)

    def test_a_closed_order_stays_as_the_bakery_was_told(self):
        self.clock(at(1))
        close_due()
        BreadStanding.objects.update(quantity=7)
        BakeryRound.objects.filter(pk=self.six.pk).update(deadline=datetime.time(5))
        self.shami.name = "بلدي"
        self.shami.save()
        self.whole.delete()
        self.assertEqual(self.quantities(self.six), {"البستان": [100, 0], "الشاطئ": [150, 0]})
        self.assertContains(self.ask(self.six, "1"), "ومينفعش يتعدل")
        self.six.delete()
        one = sheet_for(self.baker, DAY)[0]
        self.assertEqual((one["totals"][0]["name"], one["totals"][0]["quantity"]), ("شامي", 250))

    def test_nobody_is_told_about_an_order_with_nothing_in_it(self):
        self.clock(at(10))   # the deadline of 3 in the afternoon
        close_due()
        self.assertTrue(BakeryBatch.objects.get(round=self.three_pm).closed_at)
        self.assertFalse(any("3 عصرا" in text for text in self.notes_of(self.baker)))

    def test_the_app_was_stopped_at_the_deadline(self):
        self.ask(self.six, "80")
        late = at(8, day=DAY + datetime.timedelta(days=3))
        close_due(late)   # days later: what was asked for is closed, and nobody is told to make it now
        self.assertEqual(BakeryBatch.objects.get(day=DAY).closed_at, late)
        self.assertFalse(any("230" in text for text in self.notes_of(self.baker)))

    def test_a_branch_or_bread_stopped_meanwhile_is_not_made(self):
        self.ask(self.six, "80", "20")
        Branch.objects.filter(pk=self.other.pk).update(active=False)
        BreadType.objects.filter(pk=self.whole.pk).update(active=False)
        self.clock(at(1))
        close_due()
        self.assertEqual(self.quantities(self.six), {"البستان": [80]})
        self.assertIn("80 رغيف شامي.", self.notes_of(self.baker)[0])

    def test_the_alert_changes_from_its_settings(self):
        alerts.save("bakery.make", True, ["role:ops"], "اعمل {الكميات} قبل {الأوردر}")
        self.clock(at(1))
        close_due()
        self.assertEqual((self.notes_of(self.baker), self.notes_of(self.ops)), ([], ["اعمل 250 رغيف شامي قبل 6 صباحا"]))
        AlertSetting.objects.update(on=False)
        self.standing(BakeryRound.objects.get(time=datetime.time(9)), self.branch, 5)
        close_due(at(2))
        self.assertEqual(len(self.notes_of(self.ops)), 1)

    def test_the_apps_clock_closes_the_orders(self):
        from .. import reminders
        self.clock(at(1))
        # the others work in threads of their own, whose rows would stay after this test
        for other in ("early.check_soon", "digest.send_soon", "monthly.send_soon", "exports.tidy"):
            stopped = mock.patch(f"quality.{other}")
            stopped.start()
            self.addCleanup(stopped.stop)
        with self.settings(REMINDERS_ENABLED=True), mock.patch.dict(reminders._last, at=float("-inf")):
            reminders.run_soon()
        self.assertEqual(len(self.notes_of(self.baker)), 1)


class ReminderTests(BakerySetup):
    """Half an hour before the deadline, the branches that didn't do the order are reminded."""

    def setUp(self):
        super().setUp()
        Role.objects.create(code="assistant", name="مساعد مدير فرع", parent=Role.objects.get(code="ops"),
                            caps=["bread_order.view", "bread_order.edit"])
        Role.objects.filter(code="ops").update(caps=["bread_order.view", "bread_order.edit"])
        forget_roles()
        self.assistant = self.user("assistant", "assistant", [self.branch])
        self.other_bm = self.user("bm2", "branch_manager", [self.other])
        self.ops.profile.branches.set([self.branch])

    def told(self):
        return sorted(Notification.objects.values_list("user__username", flat=True))

    def test_the_manager_and_the_assistant_are_reminded_once(self):
        remind_due(at(0, 29))
        self.assertEqual(self.told(), [])
        for minute in (30, 31, 59):
            remind_due(at(0, minute))
        self.assertEqual(self.told(), ["assistant", "bm", "bm2"])   # not the operations manager, the bakery or the admin
        note = self.bm.notifications.get()
        self.assertEqual(plain(note.text), "⏰ أوردر العيش 6 صباحا (النهارده) هيتقفل 1 فجرا، فاضل 30 د، ولسه متعملش لفرع البستان. "
                                           "لو محدش عمله: هيتبعت بكميات الجدول الثابت (100 رغيف شامي).")
        self.assertEqual(note.url, f"{reverse('bakery')}?branch={self.branch.pk}#{self.key(self.six)}")

    def test_a_branch_that_did_its_order_is_not_reminded(self):
        self.ask(self.six, "80")
        remind_due(at(0, 30))
        self.assertEqual(self.told(), ["bm2"])

    def test_an_order_without_a_schedule_says_no_bread_comes(self):
        remind_due(at(9, 40))
        self.assertIn("لو محدش عمله: مش هيوصل للفرع عيش", self.bm.notifications.get().text)

    def test_nobody_is_reminded_after_the_deadline(self):
        remind_due(at(1))
        self.assertEqual(self.told(), [])

    def test_a_reminded_order_still_closes_as_usual(self):
        remind_due(at(0, 30))
        self.clock(at(1))
        close_due()
        self.assertEqual(self.quantities(self.six), {"البستان": [100, 0], "الشاطئ": [150, 0]})
        self.assertEqual(self.baker.notifications.count(), 1)

    def test_it_changes_from_the_settings(self):
        BakerySettings.objects.filter(pk=BakerySettings.get().pk).update(remind_minutes=60)
        alerts.save("bakery.remind", False, ["branch"], "")
        remind_due(at(0, 1))
        self.assertEqual(self.told(), [])
        alerts.save("bakery.remind", True, ["role:ops"], "{الفرع}: {الفاضل}")
        remind_due(at(0, 1))
        self.assertEqual(self.told(), ["ops1", "ops1"])   # the operations manager sees both branches


class SettingsTests(BakerySetup):
    def post(self, page="bakery_settings", /, **data):
        self.client.force_login(self.boss)
        return self.client.post(reverse(page), data, follow=True)

    def test_a_deadline_is_changed(self):
        self.post(list="round", pk=self.six.pk, time="06:00", deadline="22:00", fixed="on", active="on")
        self.clock(at(22, day=DAY - datetime.timedelta(days=1)))
        self.assertContains(self.ask(self.six, "10"), "ومينفعش يتعدل")

    def test_times_are_added_stopped_and_deleted(self):
        self.post(list="round", time="16:30", deadline="11:00", active="on")
        new = BakeryRound.objects.get(time=datetime.time(16, 30))
        self.assertContains(self.post(list="round", time="16:30", deadline="12:00"), "نفس الميعاد")
        self.assertContains(self.ask(new, "12"), "اتحفظ أوردر")
        self.post(list="round", pk=new.pk, time="16:30", deadline="11:00")
        self.assertNotIn(new, [slot.round for slot in coming(EVENING)])
        self.post(list="round", pk=self.six.pk, action="delete")
        self.assertFalse(BreadStanding.objects.exists())
        self.assertTrue(DeletedRecord.objects.filter(model="ميعاد أوردر عيش").exists())
        self.client.post(reverse("undo"))   # its schedule comes back with it
        self.assertEqual(BreadStanding.objects.filter(round=self.six.pk).count(), 14)

    def test_a_new_bread_shows_to_the_branches(self):
        self.post(list="bread", name="فينو", unit="كيس", order="3", active="on")
        self.client.force_login(self.bm)
        self.assertContains(self.client.get(reverse("bakery")), "فينو")

    def test_the_schedule_page_changes_one_day_of_one_branch(self):
        def cell(bakery_round, day):
            return f"q_{bakery_round.pk}_{self.whole.pk}_{day}"
        page = self.post("bakery_schedule", branch=self.other.pk, **{cell(self.six, DAY.weekday()): "40"})
        self.assertContains(page, "اتحفظ جدول عيش الشاطئ")
        self.assertContains(page, f'name="{cell(self.six, 4)}"')
        self.assertNotContains(page, f'name="{cell(self.three_pm, 4)}"')   # it has no fixed schedule
        self.assertEqual(self.quantities(self.six), {"البستان": [100, 0], "الشاطئ": [150, 40]})
        next_day = [slot for slot in slots_of_days([DAY + datetime.timedelta(days=1)]) if slot.round == self.six]
        self.assertEqual(sheet(next_day, [self.other])[0]["rows"][0]["cells"][1]["quantity"], 0)
        self.post("bakery_schedule", branch=self.other.pk, **{cell(self.six, DAY.weekday()): "x"})
        self.assertEqual(self.quantities(self.six)["الشاطئ"], [150, 40])

    def test_the_companys_tables_are_the_starting_schedule(self):
        talkha, here = Branch.objects.create(name="طلخا"), Branch.objects.create(name="السويس")
        self.standing(self.six, here, 7)   # it has quantities of its own: they stay
        import_module("quality.migrations.0144_bakery_week_start").start(apps, None)
        rows = BreadStanding.objects.filter(branch=talkha)
        self.assertEqual(rows.count(), 7 * 7)   # seven lines in its table
        friday = rows.filter(weekday=4, round__time=datetime.time(12))
        self.assertEqual(dict(friday.values_list("bread__name", "quantity")), {"شامي": 1200, "فينو": 15, "حبة كاملة": 50})
        self.assertEqual(set(BreadStanding.objects.filter(branch=here).values_list("quantity", flat=True)), {7})
        self.assertEqual(list(BreadType.objects.values_list("name", flat=True)), ["شامي", "فينو", "حبة كاملة"])

    def test_the_numbers(self):
        self.post(enabled="on", remind_minutes="30", ahead_hours="6", most="50", day_start="05:00")
        self.assertEqual(len(coming(EVENING)), 2)
        BakerySettings.objects.update(remind_minutes="30", ahead_hours=24)
        self.assertContains(self.ask(self.six, "51"), "متحفظش حاجة")
        self.post(remind_minutes="30", ahead_hours="24", most="50", day_start="05:00")   # switched off
        self.ask(self.six, "10")
        self.clock(at(1))
        close_due()
        self.assertFalse(BakeryBatch.objects.filter(round=self.six).exclude(closed_at=None).exists())

    def test_the_starting_permissions(self):
        jobs = {"a_branch": ["complaint.capa"], "a_ops": ["claim.approve", "complaint.view"],
                "a_chef": ["claim.approve", "complaint.view", "supplier_data.view"], "a_none": ["complaint.view"]}
        for code, caps in jobs.items():
            Role.objects.create(code=code, name=code, caps=caps)
        import_module("quality.migrations.0136_bakery_start").start(apps, None)
        forget_roles()
        people = [self.user(code, code) for code in jobs]
        got = {u.username: [can(u, cap) for cap in ("bread_order.edit", "bread_make.view")] for u in people}
        self.assertEqual(got, {"a_branch": [True, False], "a_ops": [True, False], "a_chef": [False, True],
                               "a_none": [False, False]})


class ApiTests(BakerySetup):
    def test_the_api(self):
        self.ask(self.six, "80")
        get = lambda user: api_more.data_bread_orders(allowed_branches(user), str(DAY), user=user)
        six = get(self.baker)["results"][0]
        self.assertEqual((six["closed"], six["totals"][0]["quantity"], len(six["branches"])), (False, 230, 2))
        self.assertEqual(six["branches"][0]["confirmed_by"], "bm")
        self.assertEqual(len(get(self.bm)["results"][0]["branches"]), 1)
        self.assertNotIn("times", get(self.bm))
        self.assertEqual(len(get(self.boss)["times"]), 7)
        with self.assertRaises(ApiError):
            get(self.insp)
