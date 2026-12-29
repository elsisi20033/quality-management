"""How the app feels on a phone («حركة الواجهة» in «الإعدادات العامة»): the sheets that rise from the bottom, what changes
before the server's answer, the grey shapes while something is loading, and the light shake. First the settings, then the
same things in a real browser (skipped without Playwright)."""
from django.urls import reverse

from .. import general
from ..models import Branch, GeneralSettings, Notification
from .helpers import ApprovalSetup, LoggedIn, set_general, setUpModule, tearDownModule  # noqa: F401
from .test_live_browser import OpenPageTests

try:
    from playwright.sync_api import expect
except ImportError:
    expect = None   # OpenPageTests is skipped then

SWITCHES = ("sheets", "instant", "skeletons", "haptics")


class PhoneFeelSettingsTests(LoggedIn):
    def setUp(self):
        self.addCleanup(general.forget)
        Branch.objects.create(name="البحر")
        Notification.objects.create(user=self.admin_user, text="تقرير جديد")

    def test_all_are_on_at_first(self):
        page = self.client.get(reverse("notifications"))
        for part in ("sheet.js", "skeleton.js", "skeleton.css", "haptics.js", " data-instant", 'class="me-menu sheet"'):
            self.assertContains(page, part)

    def test_each_switch_turns_its_part_off(self):
        gone = {"sheets": ("sheet.js", "me-menu sheet"), "instant": (" data-instant",),
                "skeletons": ("skeleton.js", "skeleton.css"), "haptics": ("haptics.js",)}
        for name, parts in gone.items():
            set_general(**{name: False})
            page = self.client.get(reverse("notifications"))
            for part in parts:
                self.assertNotContains(page, part, msg_prefix=name)

    def test_the_switches_are_on_the_settings_page(self):
        url = reverse("general_settings") + "?s=motion"
        page = self.client.get(url)
        for name in SWITCHES:
            self.assertContains(page, f'name="{name}"')
        self.client.post(url, {"motion": "on"})   # the other boxes unticked
        s = GeneralSettings.get()
        self.assertTrue(s.motion)
        self.assertFalse(any(getattr(s, name) for name in SWITCHES))


class RejectSheetTests(ApprovalSetup):
    def test_the_dialogs_of_a_report_follow_the_switch(self):
        self.addCleanup(general.forget)
        self.save_visit(ra=0)
        self.client.force_login(self.qm)
        url = reverse("detail", args=[self.visit().pk])
        self.assertContains(self.client.get(url), 'class="dlg sheet" id="rejectDlg"')
        set_general(sheets=False)
        self.assertContains(self.client.get(url), 'class="dlg" id="rejectDlg"')


class SheetTests(OpenPageTests):
    def open_reject(self):
        self.page.goto(self.live_server_url + reverse("detail", args=[self.waiting(0).pk]))
        self.show_reject()

    def show_reject(self):
        self.page.locator("#rejectBtn").tap()
        self.page.wait_for_function("() => !document.getElementById('rejectDlg').getAnimations().length")   # it rose

    def box(self):
        return self.page.locator("#rejectDlg").bounding_box()

    def pull(self, distance):
        """The finger takes the line on top and goes down, slowly."""
        grip = self.page.locator("#rejectDlg .sheet-grip").bounding_box()
        x, y = grip["x"] + grip["width"] / 2, grip["y"] + 10
        self.page.mouse.move(x, y)
        self.page.mouse.down()
        self.page.mouse.move(x, y + distance / 2)
        self.page.wait_for_timeout(400)
        self.page.mouse.move(x, y + distance)
        self.page.mouse.up()
        self.page.wait_for_timeout(350)

    def test_it_sits_at_the_bottom_and_is_pulled_down_to_close(self):
        self.open_reject()
        dialog = self.page.locator("#rejectDlg")
        box = self.box()
        self.assertEqual((box["x"], box["width"], round(box["y"] + box["height"])), (0, 320, 640))
        self.page.locator("#reason").fill("صورة ناقصة")
        self.pull(40)    # not far enough: back in its place
        expect(dialog).to_be_visible()
        self.assertEqual(round(self.box()["y"]), round(box["y"]))
        self.pull(130)
        expect(dialog).to_be_hidden()
        self.show_reject()
        expect(self.page.locator("#reason")).to_have_value("صورة ناقصة")   # what was typed is still there
        self.assertEqual(round(self.box()["y"]), round(box["y"]))
        self.page.touchscreen.tap(160, 20)   # the shade
        expect(dialog).to_be_hidden()

    def test_the_keyboard_lifts_it(self):
        self.open_reject()
        self.page.evaluate("document.documentElement.style.setProperty('--kb', '250px')")
        box = self.box()
        self.assertEqual(round(box["y"] + box["height"]), 390)
        self.assertGreaterEqual(box["y"], 0)

    def test_the_account_menu_is_pulled_down_too(self):
        self.open("notifications")
        self.page.locator("#accountMenu summary").tap()
        self.page.wait_for_function("() => !document.querySelector('.me-menu').getAnimations().length")
        grip = self.page.locator(".me-menu .sheet-grip").bounding_box()
        self.page.mouse.move(160, grip["y"] + 10)
        self.page.mouse.down()
        self.page.mouse.move(160, grip["y"] + 200, steps=4)
        self.page.mouse.up()
        expect(self.page.locator(".me-menu")).to_be_hidden()


class InstantTests(OpenPageTests):
    def setUp(self):
        super().setUp()
        self.first = Notification.objects.create(user=self.boss, text="الأول")
        Notification.objects.create(user=self.boss, text="التاني")

    def press(self, act):
        row = self.page.locator(f"[data-id='{self.first.pk}']")
        row.locator(f"[data-act={act}]").evaluate("button => button.click()")   # on a phone it is a swipe
        return row

    def hold(self):
        """The server's answers wait until the returned function is called with what to do with them."""
        held = []
        self.page.route("**/notifications/**", lambda route: held.append(route))

        def let_go(how):
            self.page.wait_for_timeout(100)
            self.assertTrue(held)
            for route in held:
                getattr(route, how)()
        return let_go

    def test_it_shows_before_the_answer_and_is_saved(self):
        self.open("notifications")
        let_go = self.hold()
        row = self.press("toggle")
        expect(row.locator(".notif.new")).to_have_count(0)
        expect(self.page.locator("[data-bell] b")).to_have_text("1")
        self.assertFalse(Notification.objects.get(pk=self.first.pk).read)   # the server doesn't know yet
        with self.page.expect_response("**/read/"):
            let_go("continue_")
        expect(self.page.locator("[data-bell] b")).to_have_text("1")
        self.assertTrue(Notification.objects.get(pk=self.first.pk).read)

    def test_what_was_not_saved_goes_back(self):
        self.open("notifications")
        for act in ("toggle", "delete"):
            let_go = self.hold()
            row = self.press(act)
            expect(self.page.locator("[data-bell] b")).to_have_text("1")
            let_go("abort")
            expect(self.page.locator(".toast.error").last).to_contain_text("جرّب تاني")
            expect(row.locator(".notif.new")).to_be_visible()
            expect(self.page.locator("[data-bell] b")).to_have_text("2")
            self.page.unroute("**/notifications/**")

    def test_switched_off_it_waits_for_the_answer(self):
        set_general(instant=False)
        self.addCleanup(general.forget)
        self.open("notifications")
        let_go = self.hold()
        row = self.press("toggle")
        self.page.wait_for_timeout(100)
        expect(row.locator(".notif.new")).to_have_count(1)
        let_go("continue_")
        expect(row.locator(".notif.new")).to_have_count(0)
        expect(self.page.locator("[data-bell] b")).to_have_text("1")

    def test_read_all_and_delete(self):
        self.open("notifications")
        self.page.locator("#readAll button").tap()
        expect(self.page.locator(".notif.new")).to_have_count(0)
        expect(self.page.locator("[data-bell] b")).to_have_count(0)
        expect(self.page.locator("#readAll button")).to_be_disabled()
        self.press("delete")
        expect(self.page.locator(".notif-row")).to_have_count(1)
        self.assertEqual(list(self.boss.notifications.values_list("text", "read")), [("التاني", True)])


class LoadingAndShakeTests(OpenPageTests):
    def test_the_first_search_shows_grey_lines_until_it_comes(self):
        self.open("approvals")
        held = []
        self.page.route("**/search/**", lambda route: held.append(route))
        self.page.locator("[data-search]").first.tap()
        self.page.locator("#searchBox input").fill("الحدائق")
        expect(self.page.locator(".srch-out .sk-row")).to_have_count(3)
        held[0].continue_()
        expect(self.page.locator(".srch-out .sk-row")).to_have_count(0)

    def test_the_phone_shakes_for_what_the_person_did(self):
        self.page.add_init_script("window.shakes = []; navigator.vibrate = (t) => { window.shakes.push(t); return true; }")
        self.open("notifications")
        self.assertEqual(self.page.evaluate("window.shakes"), [])   # nothing by itself
        self.page.evaluate("QAToast('مااتحفظش', 'error')")
        self.assertEqual(self.page.evaluate("window.shakes"), [[30, 50, 30]])
