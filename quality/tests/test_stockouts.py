"""«لاست المنتجات» (quality/stockouts/): a branch says a product ran out, the call centre sees it on top of every page
until it is back, the time between is kept, and everything about it is changed from its settings."""
import datetime
from importlib import import_module

from django.apps import apps
from django.urls import reverse
from django.utils import timezone

from .. import alerts, api_more
from ..api import ApiError
from ..deleted import for_good
from ..models import (AlertSetting, Branch, DeletedRecord, MenuProduct, Notification, Role, Stockout, StockoutSettings)
from ..permissions import allowed_branches, forget_roles
from ..stockouts import clock, duration, start_time
from .helpers import ApprovalSetup, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class StockoutSetup(ApprovalSetup):
    """The branch «البستان» with its manager, another branch, two products and somebody of the call centre."""

    def setUp(self):
        super().setUp()
        self.other = Branch.objects.create(name="الشاطئ")
        with for_good():   # the menu's starting list (migration 0139): these tests have their own products
            MenuProduct.objects.all().delete()
        self.kofta, self.rice = [MenuProduct.objects.create(name=n, order=i) for i, n in enumerate(("كفتة", "أرز"))]
        Role.objects.create(code="calls", name="كول سنتر", parent=Role.objects.get(code="admin"),
                            caps=["view_all", "complaint.view", "complaint.edit", "stockout.view", "stockout_bar.view"])
        # only the delivery managers report at first (migration 0130): here the branch and operations report too
        for code, caps in (("branch_manager", ["stockout.view", "stockout.edit"]), ("ops", ["stockout.view", "stockout.edit"]),
                           ("quality_manager", ["stockout.view", "stockout_settings.edit"])):
            role = Role.objects.get(code=code)
            role.caps = [*role.caps, *caps]
            role.save()
        forget_roles()
        self.agent = self.user("agent", "calls")

    def setting(self, **values):
        StockoutSettings.objects.filter(pk=StockoutSettings.get().pk).update(**values)

    def report(self, *products, branch=None, who=None, start=""):
        self.client.force_login(who or self.bm)
        return self.client.post(reverse("stockout_report"), {
            "branch": (branch or self.branch).pk, "product": [p.pk for p in products], "start": start}, follow=True)

    def back(self, out, who=None):
        self.client.force_login(who or self.bm)
        return self.client.post(reverse("stockout_back", args=[out.pk]), follow=True)

    def bar(self, who=None):
        self.client.force_login(who or self.agent)
        return self.client.get(reverse("stockout_bar"))


class ReportTests(StockoutSetup):
    def test_out_shows_on_every_page_of_the_call_centre_until_it_is_back(self):
        self.report(self.kofta, self.rice)
        self.client.force_login(self.agent)
        for page in ("complaints", "notifications", "help"):
            r = self.client.get(reverse(page))
            self.assertContains(r, 'class="out-bar"')
            self.assertContains(r, "كفتة")
        out = Stockout.objects.get(product=self.kofta)
        self.assertEqual((out.reported_by, out.ended_at), (self.bm, None))
        self.back(out)
        self.assertNotContains(self.bar(), "كفتة")
        self.assertContains(self.bar(), "أرز")
        self.back(Stockout.objects.get(product=self.rice))
        self.assertEqual(self.bar().content.strip(), b"")

    def test_the_time_it_was_out_is_kept(self):
        self.report(self.kofta)
        out = Stockout.objects.get()
        Stockout.objects.update(started_at=timezone.now() - datetime.timedelta(hours=1, minutes=23, seconds=5))
        self.back(out)
        out.refresh_from_db()
        self.assertEqual((out.seconds() // 60, out.ended_by), (83, self.bm))
        page = self.client.get(reverse("stockouts"))
        self.assertEqual(page.context["totals_shown"][0][1][0]["seconds"], out.seconds())
        self.assertContains(page, duration(out.seconds()))
        ended = out.ended_at
        self.back(out)   # a second press changes nothing
        out.refresh_from_db()
        self.assertEqual(out.ended_at, ended)

    def test_the_same_product_is_open_once_and_its_times_never_overlap(self):
        self.report(self.kofta)
        self.assertContains(self.report(self.kofta), "متسجل قبل كده")
        out = Stockout.objects.get()
        self.back(out)
        out.refresh_from_db()
        early = timezone.localtime(out.started_at - datetime.timedelta(minutes=30))
        self.report(self.kofta, start=f"{early:%H:%M}")
        self.assertEqual(Stockout.objects.get(ended_at=None).started_at, out.ended_at)
        self.report(self.kofta, branch=self.other, who=self.ops)   # another branch has its own
        self.assertEqual(Stockout.objects.filter(ended_at=None).count(), 2)

    def test_what_is_missing_or_not_allowed_saves_nothing(self):
        stopped = MenuProduct.objects.create(name="متوقف", active=False)
        self.report()
        self.report(stopped)
        self.report(self.kofta, start="99:99")
        self.report(self.kofta, branch=self.other)            # not this manager's branch
        r = self.report(self.kofta, who=self.agent)           # sees, doesn't report
        self.assertEqual(r.status_code, 403)
        self.assertEqual(Stockout.objects.count(), 0)
        self.report(self.kofta, branch=self.other, who=self.ops)
        out = Stockout.objects.get()
        self.assertEqual(self.back(out).status_code, 404)     # the other branch's
        self.assertEqual(self.back(out, self.agent).status_code, 403)
        self.assertEqual(self.bar(self.bm).status_code, 403)

    def test_a_deleted_product_stays_until_it_is_back(self):
        self.report(self.kofta)
        self.kofta.delete()
        self.assertContains(self.bar(), "كفتة")
        self.back(Stockout.objects.get())
        self.assertNotContains(self.bar(), "كفتة")

    def test_a_mistake_is_deleted_and_can_be_restored(self):
        self.report(self.kofta)
        out = Stockout.objects.get()
        self.client.force_login(self.bm)
        self.assertEqual(self.client.post(reverse("stockout_delete", args=[out.pk])).status_code, 403)
        self.client.force_login(self.user("boss", "admin"))
        self.client.post(reverse("stockout_delete", args=[out.pk]))
        self.assertFalse(Stockout.objects.exists())
        self.assertTrue(DeletedRecord.objects.filter(model="تبليغ منتج خلصان").exists())
        self.client.post(reverse("undo"))
        self.assertEqual(Stockout.objects.get().product, self.kofta)

    def test_the_log_filters(self):
        now = timezone.now()
        for branch, days in ((self.branch, 0), (self.other, 0), (self.branch, 20)):
            at = now - datetime.timedelta(days=days)
            Stockout.objects.create(branch=branch, product=self.kofta, product_name="كفتة", started_at=at, ended_at=at)
        self.client.force_login(self.agent)
        shown = lambda **query: self.client.get(reverse("stockouts"), query).context["count"]
        self.assertEqual(shown(), 2)
        self.assertEqual(shown(branch=self.branch.pk), 1)
        self.assertEqual(shown(product=self.rice.pk), 0)
        self.assertEqual(shown(**{"from": str(timezone.localdate() - datetime.timedelta(days=30))}), 3)


class StartTimeTests(StockoutSetup):
    def at(self, hour, minute):
        return timezone.make_aware(datetime.datetime(2026, 12, 20, hour, minute))

    def test_a_time_after_now_is_yesterdays(self):
        midnight = self.at(0, 30)
        self.assertEqual(start_time("", midnight, 12), midnight)
        self.assertEqual(start_time("00:10", midnight, 12), self.at(0, 10))
        self.assertEqual(start_time("23:40", midnight, 12), self.at(23, 40) - datetime.timedelta(days=1))

    def test_too_long_ago_or_not_a_time(self):
        self.assertIsNone(start_time("15:00", self.at(14, 0), 12))   # a time that hasn't come yet
        self.assertIsNone(start_time("abc", self.at(14, 0), 12))

    def test_words(self):
        self.assertEqual(duration(30), "أقل من دقيقة")
        self.assertEqual(duration(4980).replace("\u2068", "").replace("\u2069", ""), "1 س 23 د")


class ClockTests(StockoutSetup):
    def test_times_are_written_with_am_and_pm(self):
        written = [clock(datetime.time(*time)) for time in ((0, 30), (9, 5), (12, 0), (13, 56))]
        self.assertEqual(written, ["12:30\u00a0AM", "9:05\u00a0AM", "12:00\u00a0PM", "1:56\u00a0PM"])
        self.assertEqual(clock(None), "")

    def test_in_the_page_and_the_alert(self):
        self.report(self.kofta)
        shown = clock(Stockout.objects.get().started_at)
        self.assertContains(self.client.get(reverse("stockouts")), shown, count=2)   # what is out now, the log
        self.assertIn(shown, self.agent.notifications.get().text)


class HiddenBarTests(StockoutSetup):
    def bar_class(self):
        return "is-hidden" in self.bar().content.decode()

    def test_hidden_until_another_product_runs_out(self):
        self.report(self.kofta)
        self.assertFalse(self.bar_class())
        key = self.bar().context["bar"]["key"]
        self.client.cookies["out_hidden"] = key
        self.assertTrue(self.bar_class())
        self.assertContains(self.client.get(reverse("help")), "out-bar is-hidden")   # drawn so from the start
        self.report(self.rice)
        self.assertFalse(self.bar_class())
        self.client.cookies["out_hidden"] = self.bar().context["bar"]["key"]
        self.back(Stockout.objects.get(product=self.rice))
        self.assertTrue(self.bar_class())   # one of them is back: nothing new
        self.client.cookies["out_hidden"] = key.replace(f"{self.agent.pk}-", "0-")   # another person's, on this device
        self.assertFalse(self.bar_class())

    def test_the_switch(self):
        self.report(self.kofta)
        self.client.cookies["out_hidden"] = self.bar().context["bar"]["key"]
        self.setting(can_hide=False)
        self.assertFalse(self.bar_class())
        self.assertNotContains(self.bar(), "data-out-hide")


class BarByProductTests(StockoutSetup):
    def test_each_product_once_with_its_branches_and_no_time(self):
        self.report(self.kofta, who=self.ops, start="")
        self.report(self.kofta, self.rice, branch=self.other, who=self.ops)
        r = self.bar()
        both = sorted([self.branch, self.other], key=lambda b: (b.order, b.name))
        self.assertEqual(r.context["bar"]["products"], [{"name": "كفتة", "places": [b.name for b in both]},
                                                        {"name": "أرز", "places": [self.other.name]}])
        self.assertEqual(r.context["bar"]["count"], 2)   # products, not reports
        self.assertContains(r, "كفتة", count=1)
        self.assertNotContains(r, "data-since")
        self.back(Stockout.objects.get(product=self.kofta, branch=self.other), who=self.ops)
        self.assertEqual(self.bar().context["bar"]["products"][0], {"name": "كفتة", "places": [self.branch.name]})

    def test_a_hidden_bar_is_back_when_the_same_product_runs_out_in_another_branch(self):
        self.report(self.kofta)
        self.client.cookies["out_hidden"] = self.bar().context["bar"]["key"]
        self.assertTrue(self.bar().context["bar"]["hidden"])
        self.report(self.kofta, branch=self.other, who=self.ops)
        self.assertFalse(self.bar().context["bar"]["hidden"])


class AlertTests(StockoutSetup):
    def test_the_call_centre_is_told_both_times(self):
        self.report(self.kofta, self.rice)
        note = self.agent.notifications.get()
        self.assertEqual(note.kind, "stockouts")
        self.assertIn("كفتة، أرز", note.text)
        self.back(Stockout.objects.get(product=self.kofta))
        self.assertIn("اتوفر تاني", self.agent.notifications.first().text)
        self.assertFalse(Notification.objects.exclude(user=self.agent).exists())

    def test_switched_off_or_sent_to_others(self):
        AlertSetting.objects.create(key="stockouts.out", on=False)
        alerts.save("stockouts.back", True, ["branch", "role:ops"], "رجع {المنتج}")
        self.report(self.kofta)
        self.back(Stockout.objects.get(), who=self.ops)
        self.assertEqual(list(Notification.objects.values_list("user", "text")), [(self.bm.pk, "رجع كفتة")])


class SettingsTests(StockoutSetup):
    def post(self, **data):
        self.client.force_login(self.qm)
        return self.client.post(reverse("stockout_settings"), data, follow=True)

    def test_the_starting_list_keeps_what_is_there(self):
        MenuProduct.objects.create(name="فول", order=99, active=False)
        start = import_module("quality.migrations.0139_menu_products")
        for _ in range(2):   # a second time adds nothing
            start.start(apps, None)
        self.assertEqual(MenuProduct.objects.count(), len(set(start.PRODUCTS)) + 2)   # and كفتة, أرز
        self.assertEqual(MenuProduct.objects.filter(name="فول", order=99, active=False).count(), 1)

    def test_products_are_added_many_at_once(self):
        self.post(action="add", names="كفتة\n  فراخ   مشوية \n\nفراخ مشوية\nسلطة")
        self.assertEqual(list(MenuProduct.objects.values_list("name", flat=True)), ["كفتة", "أرز", "فراخ مشوية", "سلطة"])
        self.post(action="save", pk=self.rice.pk, name="كفتة", order="1", active="1")   # the name is taken
        self.rice.refresh_from_db()
        self.assertEqual(self.rice.name, "أرز")
        self.post(action="save", pk=self.rice.pk, name="أرز بسمتي", order="9")
        self.client.force_login(self.bm)
        shown = self.client.get(reverse("stockouts")).context["form_products"]
        self.assertEqual([p.name for group in shown for p in group["products"]],
                         ["كفتة", "فراخ مشوية", "سلطة"])
        self.post(action="delete", pk=self.rice.pk)
        self.assertFalse(MenuProduct.objects.filter(pk=self.rice.pk).exists())

    def test_the_settings_change_the_bar_and_the_page(self):
        self.report(self.kofta, self.rice)
        values = {"enabled": "on", "bar_title": "خلص خلاص", "refresh_seconds": 30, "bar_products": 1, "back_hours": 1, "past_days": 30,
                  "page_days": 3}
        self.post(**values)
        self.assertContains(self.bar(), "خلص خلاص")
        self.assertContains(self.bar(), "out-more")
        self.assertContains(self.client.get(reverse("complaints")), 'data-seconds="30"')
        page = self.client.get(reverse("stockouts"))
        self.assertEqual((page.context["end"] - page.context["start"]).days, 2)
        ago = timezone.localtime(timezone.now() - datetime.timedelta(hours=3))
        self.report(self.kofta, branch=self.other, who=self.ops, start=f"{ago:%H:%M}")
        self.assertFalse(Stockout.objects.filter(branch=self.other).exists())
        del values["enabled"]
        self.post(**values)
        self.assertEqual(self.bar().content.strip(), b"")
        self.assertNotContains(self.client.get(reverse("complaints")), "stockoutBar")
        self.report(self.kofta, branch=self.other, who=self.ops)
        self.assertFalse(Stockout.objects.filter(branch=self.other).exists())

    def test_only_with_the_permission(self):
        self.client.force_login(self.agent)
        self.assertEqual(self.client.get(reverse("stockout_settings")).status_code, 403)

    def test_its_own_link_in_the_main_menu_for_everyone_who_sees_it(self):
        self.client.force_login(self.agent)   # reads only
        page = self.client.get(reverse("help"))
        self.assertContains(page, 'data-key="stockouts"', count=1)
        self.assertContains(page, "لاست المنتجات")
        self.assertContains(page, f'href="{reverse("stockouts")}"', count=1)   # and not a second time under their name
        self.client.force_login(self.user("hr1", "hr"))
        self.assertNotContains(self.client.get(reverse("help")), 'data-key="stockouts"')

    def test_it_starts_with_the_delivery_managers_and_the_call_centre(self):
        for role in Role.objects.all():
            role.caps = [cap for cap in role.caps if not cap.startswith("stockout")]
            role.save()
        boss, _ = Role.objects.get_or_create(code="delivery_manager", defaults={"name": "مدير الدليفري"})
        Role.objects.filter(parent=boss).update(parent=None)
        area = Role.objects.create(code="area", name="مدير منطقة تجربة", parent=boss)
        Role.objects.create(code="riders", name="مشرف تجربة", parent=boss)
        Role.objects.get_or_create(code="cs_supervisor", defaults={"name": "مشرف خدمة عملاء"})
        import_module("quality.migrations.0130_stockout_caps").start(apps, None)
        forget_roles()
        having = lambda cap: {role.code for role in Role.objects.all() if cap in role.caps}
        self.assertEqual(having("stockout.edit"), {"delivery_manager", area.code})
        self.assertIn("cs_supervisor", having("stockout_bar.view"))
        self.assertLessEqual(having("stockout_bar.view"), {"cs_manager", "cs_supervisor", "cs_feedback"})
        self.assertEqual(having("stockout_settings.edit"), set())
        self.client.force_login(self.user("area1", area.code))
        self.assertContains(self.client.get(reverse("help")), 'data-key="stockouts"')   # its link in the main menu


class OpenPageTests(StockoutSetup):
    def test_the_list_of_an_open_page(self):
        self.report(self.kofta)
        out = Stockout.objects.get()
        asked = lambda: self.client.post(reverse("presence"), {"page": "/stockouts/", "list": "stockouts"}).json()["lists"]
        self.assertEqual(asked(), {"stockouts": [f"s{out.pk}"]})
        self.client.force_login(self.insp)   # without the permission
        self.assertEqual(asked(), {"stockouts": []})

    def test_the_api(self):
        self.report(self.kofta)
        self.report(self.kofta, branch=self.other, who=self.ops)
        ask = lambda user: api_more.data_stockouts(allowed_branches(user), user=user)
        self.assertEqual([o["product"] for o in ask(self.bm)["open_now"]], ["كفتة"])
        self.assertEqual((ask(self.agent)["count"], ask(self.agent)["products"][0]["times"]), (2, 2))
        self.assertNotIn("settings", ask(self.agent))
        self.assertIn("settings", ask(self.qm))
        with self.assertRaises(ApiError):
            ask(self.insp)
