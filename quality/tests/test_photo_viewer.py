"""The photo viewer (photo-viewer.js): the same on every page, moving between the page's photos, and on a form a tap
on a photo opens it while «حذف» alone takes it away. The browser tests are skipped without Playwright."""
import datetime
import os
import re
import unittest
from pathlib import Path

from django.contrib.auth.models import User
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client, SimpleTestCase
from django.urls import reverse

from ..models import Branch, Evaluation, EvaluationLine, Item, ItemScope, LinePhoto, SecuritySettings
from .helpers import _jpeg, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

TEMPLATES = Path(__file__).resolve().parent.parent / "templates" / "quality"
PHONE = {"width": 320, "height": 640}
NUMBER = ".lightbox .lb-foot .num"
# a finger moving sideways over the open photo, by `dx` px
SWIPE = """dx => {
  const box = document.querySelector('.lightbox');
  const touch = x => new Touch({identifier: 1, target: box, clientX: x, clientY: 300});
  box.dispatchEvent(new TouchEvent('touchstart', {touches: [touch(160)], changedTouches: [touch(160)]}));
  box.dispatchEvent(new TouchEvent('touchend', {touches: [], changedTouches: [touch(160 + dx)]}));
}"""


class OneViewerTests(SimpleTestCase):
    def test_every_photo_is_in_a_thumbs_row(self):
        """The viewer finds photos by their `.thumbs` row, so a photo outside one would not open."""
        found = 0
        for path in TEMPLATES.rglob("*.html"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn('class="lightbox"', text, path.name)   # no page has a viewer of its own
            for photo in re.finditer(r'<img[^>]*src="\{\{ \w+\.image\.url', text):
                found += 1
                before = text[:photo.start()]
                row = before.rfind('class="thumbs')
                self.assertNotEqual(row, -1, path.name)
                self.assertNotIn("</div>", before[row:], path.name)
                self.assertNotIn("_blank", before[before.rfind("<a "):] if "<a " in before[row:] else "", path.name)
        self.assertGreater(found, 8)


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class ViewerInTheBrowserTests(StaticLiveServerTestCase):
    def setUp(self):
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"   # as in test_mobile_layout.py
        SecuritySettings.objects.all().delete()
        SecuritySettings.objects.create(single_session=False, alert_new_device=False, bot_guard=False)
        user = User.objects.create_superuser("phone", "", "x")
        branch = Branch.objects.create(name="فرع")
        self.report = Evaluation.objects.create(branch=branch, date=datetime.date.today(), created_by=user)
        for name, photos in (("نظافة الثلاجة", 2), ("نظافة الأرضية", 1)):
            item = Item.objects.create(name=name, section="النظافة")
            ItemScope.objects.create(item=item, location_type=branch.type, max_score=2)
            line = EvaluationLine.objects.create(evaluation=self.report, item=item, item_name=name, max_score=2,
                                                 rating=0, problem=True)
            for n in range(photos):
                LinePhoto.objects.create(line=line, image=_jpeg(f"{n}.jpg"))
        client = Client()
        client.force_login(user)
        self.session = client.cookies["sessionid"].value
        playwright = sync_playwright().start()
        self.addCleanup(playwright.stop)
        browser = playwright.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None)
        self.addCleanup(browser.close)
        context = browser.new_context(viewport=PHONE, is_mobile=True, has_touch=True, service_workers="block")
        context.add_cookies([{"name": "sessionid", "value": self.session, "url": self.live_server_url}])
        self.page = context.new_page()

    def number(self):
        return self.page.locator(NUMBER).inner_text()

    def test_moving_between_the_photos_of_a_report(self):
        page = self.page
        page.goto(self.live_server_url + reverse("detail", args=[self.report.pk]))
        page.locator(".thumbs img").first.tap()
        self.assertEqual(self.number(), "1 / 3")
        self.assertTrue(page.locator(".lb-prev").is_disabled())
        first = page.locator(".lightbox img").get_attribute("src")
        page.locator(".lb-next").tap()
        self.assertEqual(self.number(), "2 / 3")
        self.assertNotEqual(page.locator(".lightbox img").get_attribute("src"), first)
        page.evaluate(SWIPE, 100)   # to the right: the next one, as the page reads from right to left
        self.assertEqual(self.number(), "3 / 3")
        self.assertTrue(page.locator(".lb-next").is_disabled())
        self.assertIn("نظافة", page.locator(".lb-foot span").inner_text())
        page.evaluate(SWIPE, 100)   # no photo after the last
        self.assertEqual(self.number(), "3 / 3")
        page.evaluate(SWIPE, -100)
        page.keyboard.press("ArrowRight")
        self.assertEqual(self.number(), "1 / 3")
        # everything is inside the narrowest phone
        out = page.evaluate("""() => [...document.querySelectorAll('.lightbox > *')].filter(e => {
            const r = e.getBoundingClientRect();
            return r.left < 0 || r.right > innerWidth || r.top < 0 || r.bottom > innerHeight; }).map(e => e.className)""")
        self.assertEqual(out, [])
        page.locator(".lb-close").tap()
        self.assertFalse(page.locator(".lightbox").is_visible())
        page.locator(".thumbs img").nth(1).tap()
        self.assertEqual(self.number(), "2 / 3")
        page.touchscreen.tap(160, 40)   # beside the photo
        self.assertFalse(page.locator(".lightbox").is_visible())
        self.assertIn(reverse("detail", args=[self.report.pk]), page.url)   # the photo's link was not followed

    def test_a_wide_finger_just_above_the_strip_opens_the_photo(self):
        """A phone moves a tap to what it thinks was meant: a finger on the photo must not tick «حذف» under it."""
        page = self.page
        page.goto(self.live_server_url + reverse("entry")
                  + f"?branch={self.report.branch_id}&date={self.report.date}&night=0")
        page.evaluate("""() => {
            document.querySelectorAll('.section.closed').forEach(s => s.classList.remove('closed'));
            document.querySelectorAll('[data-panel=photo]').forEach(p => { p.hidden = false; }); }""")
        thumb = page.locator(".thumb").first
        thumb.scroll_into_view_if_needed()
        box, strip = thumb.bounding_box(), thumb.locator(".x").bounding_box()
        finger = {"x": box["x"] + box["width"] / 2, "y": strip["y"] - 6, "radiusX": 18, "radiusY": 18}
        phone = page.context.new_cdp_session(page)
        phone.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [finger]})
        phone.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        page.locator(".lightbox").wait_for()
        self.assertFalse(thumb.locator("input").is_checked())

    def test_on_a_form_a_tap_opens_and_only_the_strip_deletes(self):
        page = self.page
        page.goto(self.live_server_url + reverse("entry")
                  + f"?branch={self.report.branch_id}&date={self.report.date}&night=0")
        page.evaluate("""() => {   // the sections and the photo panels start closed
            document.querySelectorAll('.section.closed').forEach(s => s.classList.remove('closed'));
            document.querySelectorAll('[data-panel=photo]').forEach(p => { p.hidden = false; }); }""")
        page.set_default_timeout(8000)
        thumb = page.locator(".thumb").first
        ticked = thumb.locator("input")
        thumb.locator("img").tap()
        self.assertTrue(page.locator(".lightbox").is_visible())
        self.assertFalse(ticked.is_checked())
        page.keyboard.press("Escape")
        thumb.locator(".x").tap()
        self.assertTrue(ticked.is_checked())
        self.assertFalse(page.locator(".lightbox").is_visible())
        # a photo just picked: the same
        picker = page.locator(".item input[type=file]").first
        photo = _jpeg()
        picker.set_input_files({"name": "new.jpg", "mimeType": "image/jpeg", "buffer": photo.read()})
        new = page.locator(".thumb.new:not(.busy)")
        new.locator("img").tap()
        self.assertTrue(page.locator(".lightbox").is_visible())
        page.keyboard.press("Escape")
        self.assertEqual(new.count(), 1)
        new.locator(".x").tap()
        self.assertEqual(new.count(), 0)
