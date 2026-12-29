"""The corrective action with no connection, on a phone in a real browser (capa-offline.js, sw-capa.js, offline.js): its page
opens from the copy on the phone, what is written and photographed waits there and shows again when the page is opened again,
and everything goes up by itself. The server's side is in test_capa_offline.py. Skipped without Playwright."""
import datetime
import os
import tempfile
import unittest

from django.contrib.auth.models import User
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone

from .. import general
from ..models import ApprovalPolicy, Branch, CorrectiveAction, Evaluation, EvaluationLine, Profile
from .browser import BrowserTests
from .helpers import (  # noqa: F401  (setUpModule, tearDownModule: run before / after this file's tests)
    _jpeg,
    set_general,
    setUpModule,
    tearDownModule,
)

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:
    sync_playwright = None

ON_PHONE = "محفوظ على الموبايل"
WRITTEN = {"cause": "مفيش جدول تنظيف", "immediate": "الثلاجة اتنضفت", "preventive": "جدول تنظيف يومي موقّع", "owner": "مشرف الوردية"}


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
@override_settings(MEDIA_ROOT=tempfile.mkdtemp(prefix="quality-capa-offline-"))
class CapaOfflineBrowserTests(BrowserTests):
    """The user fills in no reports, so the phone has no empty forms to fetch in the background."""

    KEPT = """async (n) => {
      const name = (await caches.keys()).find((k) => k.startsWith('qa-capa-'));
      const hit = name && await (await caches.open(name)).match('/offline/capa.json');
      const kept = hit ? await hit.json() : null;
      return !!kept && kept.at > 0 && kept.pages.length === n;
    }"""
    NO_COPIES = "async () => !(await caches.keys()).some((k) => k.startsWith('qa-capa-'))"

    def setUp(self):
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"   # as in test_mobile_layout.py
        self.addCleanup(general.forget)
        set_general(offline_visits=0)   # only the actions are kept here
        ApprovalPolicy.objects.all().delete()
        # a photo after the fix must be there, and every item is finished before it is sent
        ApprovalPolicy.objects.create(kind="quality", capa_photo=True, send_ready=False)
        branch = Branch.objects.create(name="فرع التجربة")
        self.user = User.objects.create_user("phone", password="x")
        Profile.objects.create(user=self.user, role="branch_manager", caps=["report.quality.view", "report.quality.capa"]
                               ).branches.set([branch])
        self.visit = Evaluation.objects.create(branch=branch, date=timezone.localdate() - datetime.timedelta(days=1), status="capa",
                                               created_by=self.user, stage_at=timezone.now())
        self.first, self.second = [CorrectiveAction.objects.create(
            evaluation=self.visit, line=EvaluationLine.objects.create(evaluation=self.visit, item_name=name, max_score=1, rating=0, problem=True))
            for name in ("نظافة الثلاجة", "نظافة الأرضية")]
        self.path = reverse("capa", args=[self.visit.pk])
        client = Client()
        client.force_login(self.user)
        self.session = client.cookies["sessionid"].value

    def open_phone(self, service_workers="allow"):
        playwright = sync_playwright().start()
        self.addCleanup(playwright.stop)
        browser = playwright.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None)
        self.addCleanup(browser.close)
        self.phone = browser.new_context(viewport={"width": 320, "height": 640}, is_mobile=True, has_touch=True,
                                         service_workers=service_workers)
        self.phone.add_cookies([{"name": "sessionid", "value": self.session, "url": self.live_server_url}])
        self.page = self.phone.new_page()
        # the banner's one part that shows: the others are in the page too, with their words
        self.banner, self.bar = self.page.locator("#capaNet > :visible"), self.page.locator("#syncBar")

    def goto(self, path):
        self.page.goto(self.live_server_url + path, wait_until="networkidle")

    def wait_true(self, *check):
        """Asks again until the async `check` says true (Playwright's wait_for_function doesn't wait for an async one)."""
        for _ in range(200):
            if self.page.evaluate(*check):
                return
            self.page.wait_for_timeout(100)
        self.fail(f"still not true after 20 seconds: {check[0]}")

    def write(self, action, **changes):
        """Writes every box of an item, from the list, and goes back to it."""
        self.page.click(f'.capa-row[data-open="{action.pk}"]')
        values = {**WRITTEN, "due": timezone.localdate().isoformat(), **changes}
        own = self.page.locator(f"#item-{action.pk} .capa-own")
        if own.count() and own.get_attribute("open") is None:
            own.locator("summary").click()
        for name, value in values.items():
            self.page.fill(f"#{name}_{action.pk}", value)

    def take_photo(self, action):
        photo = _jpeg()
        self.page.set_input_files(f'[data-picked][name="aphoto_{action.pk}"]',
                                  {"name": "after.jpg", "mimeType": "image/jpeg", "buffer": photo.read()})

    def back(self, action):
        self.page.click(f"#item-{action.pk} [data-back]")

    def row(self, action):
        return self.page.locator(f'.capa-row[data-open="{action.pk}"]')

    def fits(self):
        self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), 320)

    def test_the_whole_action_with_no_connection(self):
        self.open_phone()
        self.goto(reverse("help"))   # any page: the action was never opened on this phone
        self.wait_true(self.KEPT, 1)

        self.lose_connection(self.phone)
        self.goto(self.path)
        expect(self.banner).to_contain_text("مفيش نت دلوقتي")
        self.fits()

        # an item with everything but its photo, then the photo
        self.write(self.first)
        self.back(self.first)
        expect(self.row(self.first)).to_contain_text("فاضل: صورة بعد التصحيح")
        expect(self.row(self.first)).to_contain_text(ON_PHONE)
        self.page.click(f'.capa-row[data-open="{self.first.pk}"]')
        self.take_photo(self.first)
        expect(self.page.locator(f"#item-{self.first.pk} .thumb.waits")).to_have_count(1)
        self.fits()
        self.back(self.first)
        expect(self.row(self.first)).to_contain_text("تمام")

        # the other one isn't written: said at once, with nobody to ask
        self.page.click(".capa-bar [value=submit]")
        expect(self.page.locator(".toast.error")).to_contain_text("لسه فاضل 1 بند")
        self.write(self.second)
        self.take_photo(self.second)
        expect(self.page.locator(f"#item-{self.second.pk} .thumb.waits")).to_have_count(1)

        # opened again: everything is as it was left
        self.goto(self.path)
        expect(self.banner).to_contain_text("نسخة محفوظة النهارده")
        for name, value in WRITTEN.items():
            expect(self.page.locator(f"#{name}_{self.second.pk}")).to_have_value(value)
        expect(self.page.locator(".thumb.waits")).to_have_count(2)
        expect(self.page.locator("[data-shared-owner]")).to_have_value(WRITTEN["owner"])

        self.page.click(".capa-bar [value=submit]")
        expect(self.banner).to_contain_text("هيتبعت لوحده أول ما النت يرجع")
        self.fits()
        self.page.click("[data-net-cancel]")
        expect(self.banner).to_contain_text("مفيش نت دلوقتي")
        self.page.click(".capa-bar [value=submit]")
        expect(self.banner).to_contain_text("هيتبعت لوحده أول ما النت يرجع")

        # another page: the phone's list says that something waits
        self.goto(reverse("list"))
        expect(self.page.locator("#keptCapa .card")).to_contain_text("مكتوب ومستني النت")
        expect(self.bar).to_contain_text("2 بند إجراء تصحيحي")
        self.fits()
        self.assertEqual(CorrectiveAction.objects.filter(cause="").count(), 2)   # nothing has reached the server

        # the connection is back: it goes from whatever page is open
        self.get_connection_back(self.phone)
        expect(self.page.locator(".toast.success")).to_contain_text("اتبعت الإجراء التصحيحي")
        expect(self.bar).to_be_hidden()
        self.visit.refresh_from_db()
        self.assertNotIn(self.visit.status, ("capa", "capa_returned"))
        for action in (self.first, self.second):
            action.refresh_from_db()
            self.assertEqual({name: getattr(action, name) for name in WRITTEN}, WRITTEN)
            self.assertEqual((action.due, action.photos.count()), (timezone.localdate(), 1))

    def test_the_copies_go_with_the_setting_and_with_signing_out(self):
        self.open_phone()
        self.goto(self.path)
        self.wait_true(self.KEPT, 1)
        with self.between_answers():
            set_general(offline_capa=0)
        self.goto(reverse("help"))
        self.wait_true(self.NO_COPIES)

        with self.between_answers():
            set_general(offline_capa=3)
        self.goto(reverse("help"))
        self.wait_true(self.KEPT, 1)
        self.phone.clear_cookies()   # as when the account is opened on another phone, or stopped
        self.goto(reverse("list"))
        self.wait_true(self.NO_COPIES)
        self.lose_connection(self.phone)
        self.goto(self.path)
        expect(self.page.locator("body")).not_to_contain_text("نظافة الثلاجة")

    def test_the_connection_comes_and_goes_while_writing(self):
        """The page is open and says there is a connection, but the server isn't reached: the phone takes it at once, and
        the page says when it has gone up."""
        self.open_phone(service_workers="block")
        self.goto(self.path)
        expect(self.banner).to_be_hidden()
        self.phone.route("**/evaluations/*/capa/**", lambda route: route.abort())
        self.write(self.first)
        self.take_photo(self.first)
        expect(self.banner).to_contain_text("مفيش نت دلوقتي")
        self.back(self.first)
        expect(self.row(self.first)).to_contain_text(ON_PHONE)
        self.assertFalse(CorrectiveAction.objects.exclude(cause="").exists())

        self.phone.unroute("**/evaluations/*/capa/**")
        self.page.evaluate("QAOffline.sync()")
        expect(self.banner).to_contain_text("كل اللي كتبته اترفع")
        expect(self.row(self.first)).to_contain_text("اترفع")
        expect(self.page.locator(f'#item-{self.first.pk} [name="del_aphoto_{self.first.pk}"]')).to_have_count(1)
        self.first.refresh_from_db()
        self.assertEqual((self.first.cause, self.first.photos.count()), (WRITTEN["cause"], 1))

    def test_the_ready_items_go_and_the_rest_can_still_be_written(self):
        ApprovalPolicy.objects.update(send_ready=True)
        self.open_phone(service_workers="block")
        self.goto(self.path)
        self.lose_connection(self.phone)
        self.write(self.first)
        self.take_photo(self.first)
        self.back(self.first)
        self.page.click(".capa-bar [value=submit]")
        expect(self.banner).to_contain_text("هيتبعت لوحده أول ما النت يرجع")
        self.get_connection_back(self.phone)
        expect(self.banner).to_contain_text("اتبعت 1 بند. لسه فاضل 1 بند")
        self.fits()
        self.write(self.second)   # the page still works
        self.page.click("[data-net-reload], [data-net-link]:visible")
        self.page.wait_for_load_state("networkidle")
        self.second.refresh_from_db()
        self.assertEqual(self.second.cause, WRITTEN["cause"])

    def test_with_a_connection_it_is_sent_as_usual(self):
        self.open_phone(service_workers="block")
        self.goto(self.path)
        self.write(self.first)
        self.take_photo(self.first)
        self.back(self.first)
        self.page.click(".capa-bar [value=submit]")
        expect(self.page.locator("#capaLeft:visible")).to_contain_text("نظافة الأرضية")   # the server says what is left
        self.page.click("#capaLeft [data-close]")
        self.write(self.second)
        self.take_photo(self.second)
        self.back(self.second)
        expect(self.row(self.second)).to_contain_text("تمام")
        self.page.click(".capa-bar [value=submit]")
        self.page.wait_for_url("**" + reverse("detail", args=[self.visit.pk]))
        expect(self.page.locator(".toast.success")).to_contain_text("اتبعت الإجراء التصحيحي")

    def test_leaving_right_after_sending_does_not_lose_it(self):
        """«إرسال» with no connection and then another page at once: the phone's database had no time to write it."""
        self.open_phone(service_workers="block")
        self.goto(self.path)
        for action in (self.first, self.second):
            self.write(action)
            self.take_photo(action)
            self.back(action)
            expect(self.row(action)).to_contain_text("تمام")
        self.phone.route("**/evaluations/*/capa/", lambda route: route.abort())
        self.page.evaluate("() => { IDBObjectStore.prototype.add = function () { this.transaction.abort(); return {}; }; }")
        self.page.click(".capa-bar [value=submit]")
        expect(self.page.locator(".toast.error")).to_be_visible()
        self.phone.unroute("**/evaluations/*/capa/")
        self.goto(reverse("help"))
        expect(self.page.locator(".toast.success")).to_contain_text("اتبعت الإجراء التصحيحي")
        self.visit.refresh_from_db()
        self.assertNotIn(self.visit.status, ("capa", "capa_returned"))

    # What is written while the page is being closed is kept in two places (`hurry` in offline.js). WORDS makes an item's
    # words as the page does, TEXTS says what waits on the phone.
    WORDS = "(key, text) => ({ kind: 'capa', key, page: '/x/', url: '/evaluations/1/capa/1/', date: '', entries: [['cause', text]] })"
    TEXTS = "() => QAOffline.waiting(() => true).then((all) => all.map((x) => x.entries[0][1]).sort())"

    def next_page_has(self, texts):
        self.goto(reverse("help"))
        self.assertEqual(self.page.evaluate(self.TEXTS), texts)
        self.assertIsNone(self.page.evaluate("localStorage.getItem('qa-hurried')"))

    def test_what_was_kept_twice_is_there_once_and_the_newest_stays(self):
        self.open_phone(service_workers="block")
        self.phone.route("**/evaluations/*/capa/**", lambda route: route.abort())
        self.goto(reverse("help"))
        keep_both = f"""async ([inDatabase, atOnce, later]) => {{
          const words = {self.WORDS};
          if (inDatabase) await QAOffline.enqueue(words('item', inDatabase));
          localStorage.setItem('qa-hurried', JSON.stringify([{{ ...words('item', atOnce), user: QAOffline.user, queuedAt: Date.now() + later }}]));
        }}"""
        self.page.evaluate(keep_both, ["الأخير", "قبله", -60000])
        self.next_page_has(["الأخير"])
        self.page.evaluate(keep_both, [None, "أحدث منه", 60000])
        self.next_page_has(["أحدث منه"])

    def test_items_left_at_the_same_moment_are_all_kept(self):
        """The page is closed when the first of them is in the database and the second isn't yet."""
        self.open_phone(service_workers="block")
        self.phone.route("**/evaluations/*/capa/**", lambda route: route.abort())
        self.goto(reverse("help"))
        self.page.evaluate(f"""async () => {{
          const words = {self.WORDS}, now = Date.now(), add = IDBObjectStore.prototype.add;
          Date.now = () => now;
          IDBObjectStore.prototype.add = function (item) {{
            if (item.key === 'first') return add.call(this, item);
            this.transaction.abort();
            return {{}};
          }};
          await Promise.allSettled(['first', 'second'].map((key) => QAOffline.enqueue(words(key, key), {{ hurry: true }})));
        }}""")
        self.next_page_has(["first", "second"])

    def test_leaving_the_page_at_once_loses_nothing(self):
        self.open_phone(service_workers="block")
        self.goto(self.path)
        self.page.click(f'.capa-row[data-open="{self.first.pk}"]')
        self.page.fill(f"#cause_{self.first.pk}", "اتكتب وأنا ماشي")
        self.goto(reverse("help"))   # before the page had the time to save it: the next one uploads it
        for _ in range(50):
            self.first.refresh_from_db()
            if self.first.cause:
                break
            self.page.evaluate("QAOffline.sync()")
            self.page.wait_for_timeout(200)
        self.assertEqual(self.first.cause, "اتكتب وأنا ماشي")

    def test_a_photo_is_safe_as_soon_as_it_is_taken(self):
        """A weak connection: the page is closed while the photo is still going up."""
        self.open_phone(service_workers="block")
        self.goto(self.path)
        self.phone.route("**/evaluations/*/capa/*/photo/", lambda route: None)   # it never finishes
        self.page.click(f'.capa-row[data-open="{self.first.pk}"]')
        self.take_photo(self.first)
        expect(self.page.locator(f"#item-{self.first.pk} .thumb.waits")).to_have_count(1)
        self.phone.unroute("**/evaluations/*/capa/*/photo/")
        self.goto(reverse("help"))
        expect(self.page.locator(".toast.success")).to_contain_text("اترفع الإجراء التصحيحي")
        self.assertEqual(self.first.photos.count(), 1)

    def test_what_the_server_cannot_take_does_not_hold_up_the_rest(self):
        self.open_phone(service_workers="block")
        self.goto(self.path)
        self.lose_connection(self.phone)
        self.write(self.first)
        self.back(self.first)
        self.write(self.second)
        self.back(self.second)
        expect(self.row(self.second)).to_contain_text(ON_PHONE)
        self.page.evaluate("""() => QAOffline.enqueue({ kind: 'evaluation', url: '/evaluate/', draftKey: 'x', entries: [] }, {})
          .then(() => QAOffline.waiting((x) => x.kind === 'capa')).then((all) => Promise.all(all.map((x) => QAOffline.enqueue(x, { instead: x.id }))))""")
        self.phone.route("**/evaluate/", lambda route: route.fulfill(status=500, body="busy"))   # the first in the line
        self.get_connection_back(self.phone)
        expect(self.bar).to_contain_text("1 تقييم")
        for action in (self.first, self.second):
            for _ in range(50):
                action.refresh_from_db()
                if action.cause:
                    break
                self.page.wait_for_timeout(100)
            self.assertEqual(action.cause, WRITTEN["cause"])

    def test_what_the_server_refuses_is_shown_with_what_was_written(self):
        self.open_phone(service_workers="block")
        self.goto(self.path)
        self.lose_connection(self.phone)
        self.write(self.first)
        self.back(self.first)
        expect(self.row(self.first)).to_contain_text(ON_PHONE)
        self.visit.status = "closed"   # somebody ended the stage meanwhile
        self.visit.save()
        self.get_connection_back(self.phone)
        expect(self.bar).to_contain_text("البند «نظافة الثلاجة»")
        expect(self.bar).to_contain_text("مااترفعش")
        self.page.click("#syncBar summary")
        expect(self.bar).to_contain_text(WRITTEN["preventive"])
        self.fits()
        self.page.click("#syncBar [data-drop-draft]")
        expect(self.bar).to_be_hidden()
