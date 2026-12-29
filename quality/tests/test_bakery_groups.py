"""The groups of breads in «أوردرات العيش»: an order carries its groups only and may go to the store instead of the bakery,
and who writes the fixed schedule and who changes the orders themselves."""
import datetime
from importlib import import_module

from django.apps import apps
from django.urls import reverse
from django.utils import timezone

from ..bakery import close_due
from ..bakery.make_page import sheet_for
from ..bakery.slots import coming
from ..models import BakeryBatch, BakeryRound, BreadGroup, BreadStanding, BreadType, DeletedRecord, Role
from ..permissions import can, forget_roles
from .helpers import setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)
from .test_bakery import DAY, BakerySetup, at, plain

THE_DAY_BEFORE = DAY - datetime.timedelta(days=1)


class GroupSetup(BakerySetup):
    """The groups the company started with, «كيزر» in the one that goes to the store, and someone of the store."""

    def setUp(self):
        super().setUp()
        self.kaiser = BreadType.objects.create(name="كيزر", order=3)
        import_module("quality.migrations.0154_bread_groups_start").start(apps, None)
        self.venezia = BakeryRound.objects.get(name="الفينيسيا")
        Role.objects.create(code="keeper", name="أمين", parent=Role.objects.get(code="admin"), caps=["bread_store.view"])
        self.set_caps("branch_manager", ["bread_order.view", "bread_order.edit", "bread_schedule.edit"])
        self.set_caps("baker", ["bread_make.view", "bread_schedule.edit", "bakery_settings.edit"])
        self.keeper = self.user("keeper", "keeper")

    def set_caps(self, job, caps):
        Role.objects.filter(code=job).update(caps=caps)
        forget_roles()

    def ask_kaiser(self, quantity, day=DAY):
        self.client.force_login(self.bm)
        return self.client.post(reverse("bakery_save"), {
            "branch": self.branch.pk, "order": self.key(self.venezia, day), f"q_{self.kaiser.pk}": quantity}, follow=True)

    def orders_of(self, user):
        return {one["slot"].round for one in sheet_for(user)}


class StoreOrderTests(GroupSetup):
    def test_an_order_carries_the_breads_of_its_groups_only(self):
        names = {one["slot"].round: [c["name"] for c in one["rows"][0]["cells"]] for one in sheet_for(self.boss)}
        self.assertEqual(names[self.six], ["شامي", "حبة كاملة"])
        self.clock(at(9, day=THE_DAY_BEFORE))
        venezia = next(one for one in sheet_for(self.boss) if one["slot"].round == self.venezia)
        self.assertEqual([c["name"] for c in venezia["rows"][0]["cells"]], ["كيزر"])
        self.venezia.groups.clear()   # changed from the settings: no group is every bread
        venezia = next(one for one in sheet_for(self.boss) if one["slot"].round == self.venezia)
        self.assertEqual(len(venezia["rows"][0]["cells"]), 3)

    def test_it_is_asked_for_all_day_until_four_for_the_next_noon(self):
        slot = next(s for s in coming(at(0, 30, THE_DAY_BEFORE)) if s.round == self.venezia and s.day == DAY)
        self.assertEqual((slot.deadline_at, slot.deliver_at), (at(16, day=THE_DAY_BEFORE), at(12)))
        self.clock(at(15, 59, THE_DAY_BEFORE))
        self.assertContains(self.ask_kaiser("40"), "اتحفظ أوردر")
        self.clock(at(16, day=THE_DAY_BEFORE))
        self.assertContains(self.ask_kaiser("50"), "ومينفعش يتعدل")
        self.assertContains(self.ask_kaiser("60", DAY + datetime.timedelta(days=1)), "اتحفظ أوردر")   # the next one opened

    def test_the_store_sees_it_and_the_bakery_does_not(self):
        self.clock(at(9, day=THE_DAY_BEFORE))
        self.assertEqual(self.orders_of(self.keeper), {self.venezia})
        self.assertNotIn(self.venezia, self.orders_of(self.baker))
        self.assertIn(self.six, self.orders_of(self.baker))
        self.assertTrue({self.venezia, self.six} <= self.orders_of(self.bm))
        self.client.force_login(self.keeper)
        self.assertContains(self.client.get(reverse("bakery_make")), "المطلوب من المخزن")
        self.assertRedirects(self.client.get(reverse("bakery")), reverse("bakery_make"))

    def test_the_store_is_told_at_the_deadline_with_its_pdf(self):
        self.clock(at(9, day=THE_DAY_BEFORE))
        self.ask_kaiser("40")
        self.clock(at(16, day=THE_DAY_BEFORE))
        close_due()
        note = self.keeper.notifications.get()
        self.assertEqual(plain(note.text), "🍞 أوردر الفينيسيا 12 ظهرا (بكرة) اتقفل. المطلوب من المخزن: 40 رغيف كيزر. "
                                           "تقرير PDF بكمية كل فرع جاهز.")
        self.assertFalse(self.baker.notifications.filter(text__contains="كيزر").exists())
        pdf = reverse("bakery_pdf", args=[BakeryBatch.objects.get(round=self.venezia, day=DAY).pk])
        self.assertEqual(note.url, pdf)
        self.client.force_login(self.baker)
        self.assertEqual(self.client.get(pdf).status_code, 403)

    def test_a_closed_order_stays_the_stores_after_the_settings_change(self):
        self.clock(at(9, day=THE_DAY_BEFORE))
        self.ask_kaiser("40")
        self.clock(at(16, day=THE_DAY_BEFORE))
        close_due()
        BakeryRound.objects.filter(pk=self.venezia.pk).update(to_store=False, name="غيره")
        slot = next(one["slot"] for one in sheet_for(self.keeper, DAY))
        self.assertEqual((slot.to_store, slot.name), (True, "الفينيسيا"))


class WhoTests(GroupSetup):
    def test_the_operations_write_the_schedule_of_their_branches_only(self):
        cell = f"q_{self.six.pk}_{self.shami.pk}_{DAY.weekday()}"
        self.client.force_login(self.bm)
        self.assertNotContains(self.client.get(reverse("bakery_schedule")), "الشاطئ")
        self.client.post(reverse("bakery_schedule"), {"branch": self.branch.pk, cell: "70"})
        self.client.post(reverse("bakery_schedule"), {"branch": self.other.pk, cell: "70"})
        self.assertEqual(self.quantities(self.six), {"البستان": [70, 0], "الشاطئ": [150, 0]})
        self.assertEqual(self.client.get(reverse("bakery_settings")).status_code, 403)   # the times are the production's

    def test_the_production_writes_every_schedule_and_changes_the_orders(self):
        self.client.force_login(self.baker)
        self.assertContains(self.client.get(reverse("bakery_schedule")), "الشاطئ")
        self.client.post(reverse("bakery_settings"), {
            "list": "round", "pk": self.venezia.pk, "name": "الفينيسيا", "time": "11:00", "deadline": "15:00",
            "groups": [g.pk for g in BreadGroup.objects.all()], "active": "on"})
        self.venezia.refresh_from_db()
        self.assertEqual((self.venezia.time, self.venezia.to_store, self.venezia.groups.count()), (datetime.time(11), False, 3))

    def test_the_schedule_has_no_bread_that_no_fixed_order_carries(self):
        self.client.force_login(self.baker)
        page = self.client.get(reverse("bakery_schedule"))
        self.assertNotContains(page, "كيزر")
        BakeryRound.objects.filter(pk=self.venezia.pk).update(fixed=True)
        self.assertContains(self.client.get(reverse("bakery_schedule")), "كيزر")


class GroupSettingsTests(GroupSetup):
    def post(self, **data):
        self.client.force_login(self.boss)
        return self.client.post(reverse("bakery_settings"), data, follow=True)

    def test_a_group_is_added_and_deleted_and_its_breads_stay(self):
        self.post(list="group", name="حلو", order="4")
        group = BreadGroup.objects.get(name="حلو")
        self.post(list="bread", pk=self.kaiser.pk, name="كيزر", group=group.pk, unit="رغيف", order="3", active="on")
        self.kaiser.refresh_from_db()
        self.assertEqual(self.kaiser.group, group)
        self.post(list="group", pk=group.pk, action="delete")
        self.kaiser.refresh_from_db()
        self.assertIsNone(self.kaiser.group)
        self.assertTrue(DeletedRecord.objects.filter(object_label__contains="حلو").exists())

    def test_two_orders_at_the_same_time_need_different_names(self):
        self.assertContains(self.post(list="round", time="06:00", deadline="02:00", active="on"), "نفس الميعاد")
        self.post(list="round", name="تاني", time="06:00", deadline="02:00", active="on")
        self.assertEqual(BakeryRound.objects.filter(time=datetime.time(6)).count(), 2)


class StartTests(GroupSetup):
    def test_the_breads_and_orders_start_in_their_groups(self):
        self.assertEqual(dict(BreadType.objects.values_list("name", "group__name")),
                         {"شامي": "من إنتاجنا", "حبة كاملة": "من إنتاجنا", "كيزر": "فينيسيا"})
        self.assertEqual(set(self.six.groups.values_list("name", flat=True)), {"فينو بلدي", "من إنتاجنا"})
        self.assertEqual(timezone.localtime(at(16)).time(), self.venezia.deadline)
        self.assertFalse(BreadStanding.objects.filter(round=self.venezia).exists())

    def test_the_starting_permissions(self):
        jobs = {"s_ops": ["bread_order.edit"], "s_chef": ["bread_make.view"], "s_store": ["claim.edit"], "s_none": ["claim.edit"]}
        for code, caps in jobs.items():
            Role.objects.create(code=code, name="أمين مخزن" if code == "s_store" else code, caps=caps)
        BakeryRound.objects.filter(name="الفينيسيا").delete()
        import_module("quality.migrations.0154_bread_groups_start").start(apps, None)
        forget_roles()
        asked = ("bread_schedule.edit", "bakery_settings.edit", "bread_store.view")
        people = [self.user(code, code) for code in jobs]
        got = {user.username: [can(user, cap) for cap in asked] for user in people}
        self.assertEqual(got, {"s_ops": [True, False, False], "s_chef": [True, True, False],
                               "s_store": [False, False, True], "s_none": [False, False, False]})
