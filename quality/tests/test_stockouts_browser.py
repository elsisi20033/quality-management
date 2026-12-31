"""The bar of «لاست المنتجات» in a real browser: it comes and goes by itself on an open page, its timer runs, and it says
when the connection is lost. Skipped without Playwright."""
import datetime
import unittest

from django.utils import timezone

from ..models import MenuProduct, Role, Stockout, StockoutSettings, Stoppage, StoppageSettings
from .helpers import setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)
from .test_live_browser import OpenPageTests

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class BarTests(OpenPageTests):
    def setUp(self):
        super().setUp()
        role = Role.objects.get(code="approver")
        role.caps = [*role.caps, "stockout.view", "stockout.edit", "stockout_bar.view"]
        role.save()
        StockoutSettings.objects.update_or_create(pk=StockoutSettings.get().pk, defaults={"refresh_seconds": 5})
        self.products = [MenuProduct.objects.create(name=f"منتج رقم {n}", order=n) for n in range(10)]

    def test_it_comes_and_goes_by_itself(self):
        self.open("help")
        bar = self.page.locator(".out-bar")
        expect(bar).to_have_count(0)
        out = Stockout.objects.create(branch=self.branches[0], product=self.products[0], product_name="كفتة مشوية",
                                      started_at=timezone.now() - timezone.timedelta(minutes=65))
        expect(bar).to_contain_text("كفتة مشوية")   # nobody pressed anything
        self.open("stockouts")   # how long it is out is on the page only, not in the bar
        expect(bar.locator(".out-timer")).to_have_count(0)
        timer = self.page.locator(".out-row .out-timer")
        expect(timer).to_contain_text("1:05:")
        before = timer.inner_text()
        expect(timer).not_to_have_text(before)
        self.open("help")
        self.lose_connection(self.page.context)
        expect(self.page.locator("[data-out-lost]")).to_be_visible()
        self.get_connection_back(self.page.context)
        expect(self.page.locator("[data-out-lost]")).to_be_hidden()
        Stockout.objects.filter(pk=out.pk).update(ended_at=timezone.now())
        expect(bar).to_have_count(0)

    def test_the_bar_of_the_stopped_places_is_hidden_alone(self):
        """Both bars are on the page: hiding one leaves the other, and the new one comes by itself too."""
        role = Role.objects.get(code="approver")
        role.caps = [*role.caps, "stoppage.view", "stoppage_bar.view"]
        role.save()
        StoppageSettings.objects.update_or_create(pk=StoppageSettings.get().pk, defaults={"refresh_seconds": 5})
        Stockout.objects.create(branch=self.branches[0], product=self.products[0], product_name="كفتة")
        self.open("help")
        stopped, out = self.page.locator("#stoppageBar"), self.page.locator("#stockoutBar")
        expect(stopped.locator(".out-bar")).to_have_count(0)
        Stoppage.objects.create(branch=self.branches[0], reason_name="قطع كهرباء", started_at=timezone.now())
        expect(stopped).to_contain_text("قطع كهرباء")
        stopped.get_by_role("button", name="إخفاء").click()
        self.open("help")
        expect(stopped.locator(".out-list")).to_be_hidden()
        expect(out.locator(".out-list")).to_be_visible()

    def bar_height(self):
        """Read in one step inside the page: the page puts a new bar in the place of the first one as soon as it opens,
        and a bar found just before that is gone when it is measured."""
        return self.page.evaluate("document.querySelector('.out-bar').getBoundingClientRect().height")

    def test_it_is_small_and_can_be_hidden(self):
        def add(n):
            Stockout.objects.create(branch=self.branches[0], product=self.products[n], product_name=f"منتج {n}")
        add(0)
        self.page.set_viewport_size({"width": 1280, "height": 720})
        self.open("help")
        bar = self.page.locator(".out-bar")
        self.assertLess(self.bar_height(), 50)
        self.page.get_by_role("button", name="إخفاء").click()
        expect(bar.locator(".out-list")).to_be_hidden()
        self.assertLess(self.bar_height(), 36)
        self.open("help")
        expect(bar.locator(".out-list")).to_be_hidden()   # on the next page too
        add(1)
        expect(bar.locator(".out-list")).to_be_visible()   # something new ran out
        self.page.get_by_role("button", name="إخفاء").click()
        self.page.get_by_role("button", name="إظهار").click()
        expect(bar.locator(".out-list")).to_be_visible()
        self.open("help")
        expect(bar.locator(".out-list")).to_be_visible()

    def test_writing_one_from_before(self):
        self.open("stockouts")
        form = self.page.locator("#past")
        expect(form.locator("form")).to_be_hidden()
        form.locator("summary").click()
        form.locator("[data-out-search]").fill("رقم 3")
        expect(form.locator(".chip-chk:visible")).to_have_count(1)
        expect(self.page.locator(".out-form").get_by_text("منتج رقم 4")).to_be_visible()   # each form has its own search
        form.locator(".chip-chk:visible").click()
        start = timezone.localtime() - datetime.timedelta(hours=5)
        form.locator("[name=branch]").select_option(str(self.branches[0].pk))
        form.locator("[name=started_at]").fill(f"{start:%Y-%m-%dT%H:%M}")
        form.get_by_role("button", name="سجّل").click()
        expect(form.locator(".field-err")).to_be_in_viewport()   # no end was written
        form.locator("[name=ended_at]").fill(f"{start + datetime.timedelta(hours=2):%Y-%m-%dT%H:%M}")
        form.get_by_role("button", name="سجّل").click()
        expect(self.page.locator(".table")).to_contain_text("منتج رقم 3")
        self.assertEqual(Stockout.objects.get().seconds(), 2 * 3600)

    def test_until_when_follows_the_branch(self):
        closing = self.branches[0]
        closing.closes_at = datetime.time(2, 0)
        closing.save()
        self.open("stockouts")
        day, minutes = self.page.locator(".chip-chk:has([value=day])"), self.page.locator("#outMinutes")
        self.page.select_option("#outBranch", str(closing.pk))
        expect(day).to_contain_text("2:00\u00a0AM")
        day.tap()
        expect(minutes).to_be_hidden()
        self.page.select_option("#outBranch", str(self.branches[1].pk))   # works 24 hours
        expect(day).to_be_hidden()
        expect(self.page.locator("[value=open]")).to_be_checked()
        self.page.locator(".chip-chk:has([value=span])").tap()
        expect(minutes).to_be_visible()

    def test_reporting_and_back_from_a_phone(self):
        self.open("stockouts")
        self.page.select_option("#outBranch", label="الحدائق")
        self.page.fill("[data-out-search]", "رقم 7")
        expect(self.page.locator("[data-out-products] .chip-chk:visible")).to_have_count(1)
        self.page.locator("[data-out-products] .chip-chk:visible").tap()
        self.page.get_by_role("button", name="بلّغ إنه خلص").tap()
        expect(self.page.locator(".out-bar")).to_contain_text("منتج رقم 7")
        self.page.get_by_role("button", name="اتوفر").tap()
        expect(self.page.locator(".out-bar")).to_have_count(0)
        self.assertIsNotNone(Stockout.objects.get().ended_at)
