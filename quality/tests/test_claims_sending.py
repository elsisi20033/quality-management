"""Sending «بلاغ جديد» from a phone (claims-form.js, photo-shrink.js): the photos are made small first, and when the
connection fails the page stays as it was, to send again. The browser tests are skipped without Playwright."""
import io
import os
import unittest

from django.contrib.auth.models import User
from django.test import Client, override_settings
from django.urls import reverse
from PIL import Image

from .. import general
from ..models import Branch, Claim, ClaimSettings, ClaimUrgency, Department, GeneralSettings, SecuritySettings
from .browser import BrowserTests
from .helpers import TMP_MEDIA, _jpeg, setUpModule, tearDownModule  # noqa: F401
from .test_claims import ClaimSetup

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

SENT_SIDE = """async () => {
  const photo = await createImageBitmap(document.querySelector('[data-picked]').files[0]);
  return Math.max(photo.width, photo.height);
}"""


class AnswerTests(ClaimSetup):
    """What the page's script gets back."""

    def send(self, **data):
        self.client.force_login(self.bm)
        return self.client.post(reverse("claim_new"), {
            "branch": self.branch.pk, "row": "0", "p0-kind": "maintenance", "p0-equipment": "ثلاجة العرض",
            "p0-problem": "مش بتسقّع", "p0-urgency": self.urgent.pk, **data}, headers={"X-Entry-Sync": "1"})

    def test_the_address_of_the_claim_it_opened(self):
        answer = self.send(**{"p0-photos": _jpeg()})
        claim = Claim.objects.get()
        self.assertEqual(claim.photos.count(), 1)
        self.assertEqual(answer.json(), {"ok": True, "url": reverse("claim_detail", args=[claim.pk])})
        self.assertContains(self.client.get(answer.json()["url"]), "البلاغ وصل")   # said on the page that opens

    def test_what_is_wrong_in_each_problem(self):
        answer = self.send(**{"p0-problem": ""})
        self.assertEqual(answer.status_code, 422)
        self.assertEqual([box["row"] for box in answer.json()["fields"]], ["0"])
        self.assertIn("اكتب المشكلة", answer.json()["fields"][0]["html"])
        self.assertFalse(Claim.objects.exists())

    def test_sent_again_after_a_lost_answer_is_not_opened_twice(self):
        self.send()
        again = self.send()
        self.assertEqual(again.status_code, 422)
        self.assertIn("p0-same_ok", again.json()["fields"][0]["html"])
        self.assertEqual(Claim.objects.count(), 1)

    def test_a_branch_that_is_not_theirs(self):
        self.assertEqual(self.send(branch="99999").json()["errors"], ["اختار الفرع."])


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
@override_settings(MEDIA_ROOT=TMP_MEDIA)
class PhoneTests(BrowserTests):
    def setUp(self):
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"   # as in test_mobile_layout.py
        self.boss = User.objects.create_superuser("boss", "", "x")
        self.branch = Branch.objects.create(name="البستان")
        ClaimSettings.objects.update_or_create(pk=ClaimSettings.get().pk, defaults={"department": Department.objects.create(name="الصيانة")})
        ClaimUrgency.objects.all().delete()   # nothing to choose: only the words and the photo
        self.addCleanup(general.forget)
        GeneralSettings.objects.update_or_create(pk=GeneralSettings.get().pk, defaults={"image_side": 900})
        general.forget()
        SecuritySettings.objects.all().delete()
        SecuritySettings.objects.create(single_session=False, alert_new_device=False, bot_guard=False)
        client = Client()
        client.force_login(self.boss)
        playwright = sync_playwright().start()
        self.addCleanup(playwright.stop)
        browser = playwright.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None)
        self.addCleanup(browser.close)
        self.phone = browser.new_context(viewport={"width": 320, "height": 640}, service_workers="block")
        self.phone.add_cookies([{"name": "sessionid", "value": client.cookies["sessionid"].value, "url": self.live_server_url}])
        self.page = self.phone.new_page()
        self.page.set_default_timeout(8000)
        self.wrong = []
        self.page.on("pageerror", lambda e: self.wrong.append(str(e)))
        self.page.goto(f"{self.live_server_url}{reverse('claim_new')}?kind=maintenance&branch={self.branch.pk}")

    def write(self):
        self.page.fill("#p0-eq", "ثلاجة العرض")
        self.page.fill("#p0-pr", "مش بتسقّع")
        photo = io.BytesIO()
        Image.effect_noise((2400, 1800), 60).convert("RGB").save(photo, "JPEG", quality=95)   # heavy, as a phone's photo
        self.page.locator("[data-pick]").last.set_input_files(
            {"name": "fridge.jpg", "mimeType": "image/jpeg", "buffer": photo.getvalue()})

    def test_the_photo_is_small_before_it_is_sent(self):
        self.write()
        self.page.wait_for_function("document.querySelector('[data-picked]').files[0].size < 1024 * 1024")
        self.assertEqual(self.page.evaluate(SENT_SIDE), 900)   # «أطول ضلع للصورة» in the settings
        self.assertEqual(self.page.locator(".thumb.new").count(), 1)
        self.assertEqual(self.wrong, [])

    def test_a_lost_connection_keeps_the_page_and_the_second_try_sends_it(self):
        page = self.page
        self.write()
        self.lose_connection(self.phone)
        page.click("[data-send]")
        page.wait_for_selector("[data-not-sent]:not([hidden])")
        self.assertIn("النت ضعيف", page.inner_text("[data-not-sent]"))
        self.assertEqual(page.input_value("#p0-pr"), "مش بتسقّع")
        self.assertEqual(page.locator(".thumb.new").count(), 1)
        self.assertFalse(page.evaluate("document.documentElement.scrollWidth > innerWidth"))
        self.get_connection_back(self.phone)
        with page.expect_navigation(url="**/claims/*/"):
            page.click("[data-send]")
        with self.between_answers():
            self.assertEqual(Claim.objects.get().photos.count(), 1)
        self.assertEqual(self.wrong, [])

    def test_what_the_server_refuses_shows_in_the_card_and_the_photo_stays(self):
        page = self.page
        with self.between_answers():
            Claim.objects.create(branch=self.branch, equipment="ثلاجة العرض", problem="مش بتسقّع", opened_by=self.boss)
        self.write()
        page.click("[data-send]")
        page.click("text=دي مشكلة تانية")
        self.assertEqual(page.locator(".thumb.new").count(), 1)
        with page.expect_navigation(url="**/claims/*/"):
            page.click("[data-send]")
        with self.between_answers():
            self.assertEqual(Claim.objects.count(), 2)
        self.assertEqual(self.wrong, [])
