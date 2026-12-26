"""«التقرير فاكر الفرع» on a phone, in a real browser: a tap on a ready note writes it, a second one takes it away, the photo
of last time opens large, and saving still asks for a rating and a photo of today. Skipped without Playwright."""
import datetime
import os
import tempfile
import unittest

from django.contrib.auth.models import User
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone

from ..models import ApprovalPolicy, Branch, Evaluation, EvaluationLine, LinePhoto, SecuritySettings
from .helpers import _jpeg, make_item, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
@override_settings(MEDIA_ROOT=tempfile.mkdtemp(prefix="quality-last-time-"))
class LastTimeOnThePhoneTests(StaticLiveServerTestCase):
    def setUp(self):
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"   # as in test_mobile_layout.py
        SecuritySettings.objects.all().delete()
        SecuritySettings.objects.create(single_session=False, alert_new_device=False, bot_guard=False)
        ApprovalPolicy.objects.all().delete()   # the procedure as it starts: a problem needs a photo
        boss = User.objects.create_superuser("phone", "", "x")
        branch = Branch.objects.create(name="الحدائق")
        self.item = make_item("نظافة الثلاجة", section="النظافة")
        for days, note in ((3, "بقايا أكل على الرف\nوالباب مش نضيف"), (9, "الرف محتاج تنظيف")):
            e = Evaluation.objects.create(branch=branch, date=timezone.localdate() - datetime.timedelta(days),
                                          status="closed", created_by=boss)
            line = EvaluationLine.objects.create(evaluation=e, item=self.item, item_name=self.item.name, section="النظافة",
                                                 max_score=1, rating=0, problem=True, note=note)
            LinePhoto.objects.create(line=line, image=_jpeg())
        client = Client()
        client.force_login(boss)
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
        expect.set_options(timeout=8000)
        self.page.goto(f"{self.live_server_url}{reverse('entry')}?branch={branch.pk}&night=0")
        self.page.tap("#foldAll")

    def test_a_tap_writes_the_note(self):
        page = self.page
        self.assertEqual(page.locator(".seg input:checked").count(), 0)
        page.tap(f"label[for=i{self.item.pk}_0]")   # a problem: the note opens, with the ready ones under it
        note, chips = page.locator(f"#note_{self.item.pk}"), page.locator(".tip")
        self.assertEqual(chips.all_inner_texts(), ["زي المرة اللي فاتت", "الرف محتاج تنظيف"])
        chips.first.tap()
        expect(note).to_have_value("بقايا أكل على الرف\nوالباب مش نضيف")
        expect(chips.first).to_have_attribute("aria-pressed", "true")
        self.assertNotEqual(page.evaluate("document.activeElement.tagName"), "TEXTAREA")   # no keyboard over the page
        chips.last.tap()
        expect(note).to_have_value("بقايا أكل على الرف\nوالباب مش نضيف\nالرف محتاج تنظيف")
        chips.first.tap()   # a wrong tap is undone by another one
        expect(note).to_have_value("الرف محتاج تنظيف")
        note.fill("النهارده الرف محتاج تنظيف تاني")
        expect(chips.last).to_have_attribute("aria-pressed", "false")
        chips.last.tap()    # already said in what the person wrote: their words aren't touched
        expect(note).to_have_value("النهارده الرف محتاج تنظيف تاني")
        # the photo of last time doesn't count: today's is still asked for
        page.tap("button[form=f]")
        expect(page.locator(".toast.error")).to_contain_text("من غير صورة")

    def test_the_photo_of_last_time(self):
        photo = self.page.locator(".was .thumbs img")
        photo.tap()
        expect(self.page.locator(".lightbox .lb-foot")).to_contain_text("المرة اللي فاتت: نظافة الثلاجة")
        self.page.locator(".lb-close").tap()
        box = self.page.locator(".was").bounding_box()
        self.assertTrue(box["x"] >= 0 and box["x"] + box["width"] <= 320, box)
        # a photo that can't be opened (no connection) goes away
        photo.evaluate("img => { img.src = '/media/not-there.jpg'; }")
        expect(self.page.locator(".was img")).to_have_count(0)
