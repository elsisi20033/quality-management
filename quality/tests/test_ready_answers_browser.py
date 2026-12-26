"""«الإجراء بصورة ودوسة» on a phone, in a real browser: a tap on a whole answer fills the boxes and is saved, what the person
had typed comes back, and a photo goes up by itself. Skipped without Playwright."""
import os
import tempfile
import unittest

from django.contrib.auth.models import User
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone

from ..models import (
    ApprovalPolicy,
    Branch,
    CauseType,
    CorrectiveAction,
    Evaluation,
    EvaluationLine,
    SecuritySettings,
)
from .helpers import _jpeg, make_item, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:
    sync_playwright = None

DAILY = ("مفيش جدول تنظيف", "الثلاجة اتنضفت", "جدول تنظيف يومي موقّع")


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
@override_settings(MEDIA_ROOT=tempfile.mkdtemp(prefix="quality-ready-answers-"))
class ReadyAnswersOnThePhoneTests(StaticLiveServerTestCase):
    def setUp(self):
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"   # as in test_mobile_layout.py
        SecuritySettings.objects.all().delete()
        SecuritySettings.objects.create(single_session=False, alert_new_device=False, bot_guard=False)
        ApprovalPolicy.objects.all().delete()   # the procedure as it starts
        self.type = CauseType.objects.filter(active=True).first() or CauseType.objects.create(name="العمالة")
        boss = User.objects.create_superuser("phone", "", "x")
        item, today = make_item("نظافة الثلاجة", section="النظافة"), timezone.localdate()
        accepted = dict(zip(("cause", "immediate", "preventive"), DAILY, strict=True), review="accepted", cause_type=self.type)
        for name, status, values in (("الشاطئ", "closed", accepted), ("الحدائق", "capa", {})):
            e = Evaluation.objects.create(branch=Branch.objects.create(name=name), date=today, status=status,
                                          created_by=boss, stage_at=timezone.now())
            line = EvaluationLine.objects.create(evaluation=e, item=item, item_name=item.name, max_score=1, rating=0,
                                                 problem=True, note="بقايا أكل على الرف")
            self.action = CorrectiveAction.objects.create(evaluation=e, line=line, **values)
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
        self.page.goto(f"{self.live_server_url}{reverse('capa', args=[e.pk])}#item-{self.action.pk}")
        self.answer = self.page.locator(".capa-whole")

    def box(self, name):
        return self.page.locator(f"#{name}_{self.action.pk}")

    def saved(self):
        """The answer kept on the server, once the page says it was saved."""
        expect(self.page.locator(".capa-item [data-saved]")).to_have_text("اتحفظ ✓")
        self.action.refresh_from_db()
        return self.action.answer, self.action.cause, self.action.immediate, self.action.preventive

    def test_a_tap_answers_the_item(self):
        page = self.page
        expect(self.box("cause")).to_be_hidden()   # nothing to type unless the person wants to
        self.answer.tap()
        expect(self.answer).to_have_attribute("aria-pressed", "true")
        self.assertEqual(self.saved(), ("action", *DAILY))
        self.assertEqual(self.action.cause_type, self.type)
        expect(self.box("cause")).to_be_hidden()   # nothing left to write in the boxes
        expect(page.locator(".capa-write summary [data-full]")).to_be_visible()   # «… اتملوا. دوس للتعديل»
        expect(page.locator(".capa-write summary [data-empty]")).to_be_hidden()
        self.assertEqual(page.evaluate("document.documentElement.scrollWidth - innerWidth"), 0)
        # edited by hand: it isn't that answer any more
        page.locator(".capa-write summary").tap()
        self.box("preventive").fill("جدول تنظيف مرتين في اليوم")
        expect(self.answer).to_have_attribute("aria-pressed", "false")
        # and what was typed isn't lost to a tap
        self.answer.tap()
        expect(self.box("preventive")).to_have_value(DAILY[2])
        page.locator("[data-typed]").tap()
        expect(self.box("preventive")).to_have_value("جدول تنظيف مرتين في اليوم")
        expect(page.locator("[data-typed]")).to_be_hidden()

    def test_a_second_tap_takes_it_away(self):
        self.answer.tap()
        self.saved()
        self.answer.tap()
        expect(self.box("cause")).to_have_value("")
        expect(self.answer).to_have_attribute("aria-pressed", "false")
        expect(self.page.locator("[data-typed]")).to_be_hidden()

    def test_the_photo_goes_up_by_itself(self):
        step = self.page.locator(".capa-do-photo .capa-n")
        done = "n => getComputedStyle(n, '::after').content"
        self.assertEqual(step.evaluate(done), "none")
        photo = _jpeg("after.jpg")
        self.page.locator("[data-panel=action] [data-pick]").first.set_input_files(
            {"name": "after.jpg", "mimeType": "image/jpeg", "buffer": photo.read()})
        expect(self.page.locator(f"[name=del_aphoto_{self.action.pk}]")).to_have_count(1)
        self.assertEqual(self.action.photos.count(), 1)
        self.assertEqual(step.evaluate(done), '"✓"')
        expect(self.page.locator(f"[name=answer_{self.action.pk}][value=action]")).to_be_checked()
