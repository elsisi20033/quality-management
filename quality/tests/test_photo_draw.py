"""Drawing on a photo before it is sent (photo-draw.js): the pencil on a new photo's preview, the marks on the photo
that is saved, and the switch in «الإعدادات › تسهيل الاستخدام». The browser tests are skipped without Playwright."""
import io
import os
import unittest

from django.contrib.auth.models import User
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client, override_settings
from django.urls import reverse
from PIL import Image

from .. import general
from ..models import Branch, GeneralSettings, LinePhoto, SecuritySettings
from .helpers import TMP_MEDIA, LoggedIn, make_item, setUpModule, tearDownModule  # noqa: F401

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

# the photo that waits to be sent, as the server will get it
SENT = """async () => {
  const file = document.querySelector('.item input[type=file], [data-picked]').files[0];
  return [...new Uint8Array(await file.arrayBuffer())];
}"""


def red_dots(photo):
    """How many pixels are the red of a mark, in a photo that was all white."""
    return sum(1 for r, g, b in photo.convert("RGB").getdata() if r > 170 and g < 110 and b < 130)


class SwitchTests(LoggedIn):
    def test_the_script_is_there_only_while_the_setting_is_on(self):
        self.addCleanup(general.forget)
        branch = Branch.objects.create(name="البستان")
        pages = [reverse("entry") + f"?branch={branch.pk}", reverse("complaint_new")]
        for url in pages:
            self.assertContains(self.client.get(url), "photo-draw.js")
        s = GeneralSettings.get()
        s.easy_draw = False
        s.save()
        for url in pages:
            page = self.client.get(url)
            self.assertNotContains(page, "photo-draw.js")
            self.assertNotContains(page, "دوس على القلم")


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
@override_settings(MEDIA_ROOT=TMP_MEDIA)
class DrawingTests(StaticLiveServerTestCase):
    def setUp(self):
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"   # as in test_mobile_layout.py
        SecuritySettings.objects.all().delete()
        SecuritySettings.objects.create(single_session=False, alert_new_device=False, bot_guard=False)
        client = Client()
        client.force_login(User.objects.create_superuser("phone", "", "x"))
        self.branch = Branch.objects.create(name="البستان")
        make_item("نظافة الثلاجة", section="النظافة")
        playwright = sync_playwright().start()
        self.addCleanup(playwright.stop)
        browser = playwright.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None)
        self.addCleanup(browser.close)
        context = browser.new_context(viewport={"width": 320, "height": 640}, is_mobile=True, has_touch=True,
                                      service_workers="block")
        context.add_cookies([{"name": "sessionid", "value": client.cookies["sessionid"].value,
                              "url": self.live_server_url}])
        self.page = context.new_page()
        self.page.set_default_timeout(8000)

    def pick(self, box):
        """Picks a white photo in the file box, and waits for its pencil."""
        white = io.BytesIO()
        Image.new("RGB", (800, 600), "white").save(white, "JPEG")
        box.set_input_files({"name": "fridge.jpg", "mimeType": "image/jpeg", "buffer": white.getvalue()})
        self.page.locator(".thumb.new .draw-btn").wait_for()

    def open_entry(self):
        self.page.goto(self.live_server_url + reverse("entry") + f"?branch={self.branch.pk}")
        self.page.click("#foldAll")
        self.page.locator("[data-open=photo]").click()
        self.pick(self.page.locator(".item input[type=file]"))

    def draw(self, x1, y1, x2, y2):
        """Moves the finger over the photo: the places are parts of its width and height."""
        r = self.page.locator(".draw canvas").bounding_box()
        self.page.mouse.move(r["x"] + r["width"] * x1, r["y"] + r["height"] * y1)
        self.page.mouse.down()
        self.page.mouse.move(r["x"] + r["width"] * x2, r["y"] + r["height"] * y2, steps=4)
        self.page.mouse.up()

    def sent(self):
        return Image.open(io.BytesIO(bytes(self.page.evaluate(SENT))))

    def open_pencil(self):
        self.page.locator(".thumb.new .draw-btn").click()
        self.page.locator(".draw canvas").wait_for()
        # the window comes up with a small movement: wait until it is in its place
        self.page.evaluate("Promise.all(document.querySelector('.draw').getAnimations().map(a => a.finished))")

    def finish(self):
        self.page.click(".draw [data-done]")
        self.page.locator(".draw").wait_for(state="hidden")

    def test_a_circle_is_on_the_photo_that_is_saved(self):
        self.open_entry()
        self.assertEqual(red_dots(self.sent()), 0)
        self.open_pencil()
        out = self.page.evaluate("""() => [...document.querySelectorAll('.draw *')].filter(e => {
            const r = e.getBoundingClientRect();
            return r.left < 0 || r.right > innerWidth || r.top < 0 || r.bottom > innerHeight;
        }).map(e => e.outerHTML.slice(0, 40) + JSON.stringify(e.getBoundingClientRect()))""")
        self.assertEqual(out, [])   # all of it is on the narrowest phone
        self.draw(.2, .2, .8, .7)
        self.finish()
        self.assertGreater(red_dots(self.sent()), 500)
        self.page.locator(".seg label.r0").click()
        note = self.page.locator("[data-panel=note] textarea")
        note.fill("مية على الرف")
        with self.page.expect_navigation():
            self.page.click("button[form=f]")
        with Image.open(LinePhoto.objects.get().image.path) as saved:
            self.assertGreater(red_dots(saved), 300)

    def test_undo_cancel_and_going_on_later(self):
        self.open_entry()
        self.open_pencil()
        undo = self.page.locator(".draw [data-back]")
        self.assertTrue(undo.is_disabled())
        self.draw(.2, .2, .5, .5)
        one = self.page.evaluate("document.querySelector('.draw canvas').toDataURL()")
        self.page.click("[data-tool=arrow]")
        self.draw(.9, .1, .7, .4)
        undo.click()   # the arrow alone goes
        self.assertEqual(self.page.evaluate("document.querySelector('.draw canvas').toDataURL()"), one)
        self.page.click(".draw [data-cancel]")
        self.assertEqual(red_dots(self.sent()), 0)   # cancelled: the photo is as it was
        self.open_pencil()
        self.page.locator(".draw canvas").click()     # a tap alone draws too
        self.finish()
        self.assertGreater(red_dots(self.sent()), 100)
        self.open_pencil()                              # opened again: the mark can still be taken back
        undo.click()
        self.finish()
        self.assertEqual(red_dots(self.sent()), 0)

    def test_the_middle_of_the_preview_still_opens_the_photo(self):
        self.open_entry()
        self.page.locator(".thumb.new img").tap()
        self.assertTrue(self.page.locator(".lightbox").is_visible())
        self.page.locator(".lb-draw").tap()   # and drawing can start from there
        self.page.locator(".draw").wait_for()
        self.assertFalse(self.page.locator(".lightbox").is_visible())

    def test_a_complaints_photo(self):
        self.page.goto(self.live_server_url + reverse("complaint_new"))
        self.pick(self.page.locator("[data-pick]").last)
        self.open_pencil()
        self.page.click("[data-tool=free]")
        self.draw(.2, .5, .8, .5)
        self.finish()
        self.assertGreater(red_dots(self.sent()), 100)
        self.assertEqual(self.page.locator(".thumb.new").count(), 1)
