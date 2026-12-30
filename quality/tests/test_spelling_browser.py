"""«تصحيح الكتابة» on a phone (spelling-fix.js), on the notes of a quality visit: nothing changes before the person
accepts, «حفظ» waits for the correction, and no answer never stops the saving. The service is replaced by a made-up
answer. Skipped without Playwright."""
import os
import unittest
from unittest import mock

from django.contrib.auth.models import User
from django.test import Client, override_settings
from django.urls import reverse

from ..models import Branch, Evaluation, SecuritySettings, SpellingSettings
from ..spelling import secret, services
from .browser import BrowserTests
from .helpers import TMP_MEDIA, make_item, setUpModule, tearDownModule  # noqa: F401

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

SLIPS = {"تفيذ": "تنفيذ", "العميله": "العميلة", "الثلاجه": "الثلاجة"}


def service(settings, text):
    """As a real service: the text with its slips corrected, and a question about «بعد استلامه»."""
    for wrong, right in SLIPS.items():
        text = text.replace(wrong, right)
    return text, [("بعد استلامه", "بعدم استلامه")] if "بعد استلامه" in text else []


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
@override_settings(MEDIA_ROOT=TMP_MEDIA)
class NotesOnThePhoneTests(BrowserTests):
    def setUp(self):
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"   # as in test_mobile_layout.py
        SecuritySettings.objects.all().delete()
        SecuritySettings.objects.create(single_session=False, alert_new_device=False, bot_guard=False)
        SpellingSettings.objects.all().delete()
        SpellingSettings.objects.create(gemini_key=secret.lock("k"), save_wait=3)
        client = Client()
        client.force_login(User.objects.create_superuser("phone", "", "x"))
        self.branch = Branch.objects.create(name="الشروق")
        self.item = make_item("نظافة الثلاجة", section="النظافة")
        asked = mock.patch.object(services, "ask", side_effect=service)
        self.asked = asked.start()
        self.addCleanup(asked.stop)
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
        self.open()

    def open(self):
        self.page.goto(self.live_server_url + reverse("entry") + f"?branch={self.branch.pk}")
        self.note = self.page.locator(f"#note_{self.item.pk}")
        self.panel = self.page.locator(f'[data-for="note_{self.item.pk}"][data-spelling]')

    def write(self, text):
        """Rates the item, writes its note and leaves the field."""
        self.page.click("#foldAll")
        self.page.locator(".seg label").first.click()
        self.page.locator("[data-open=note]").click()
        self.note.fill(text)
        self.note.blur()

    def save(self):
        self.page.click(".dock button")

    def saved(self):
        """The line of the visit, once its page is open."""
        self.page.wait_for_url(lambda url: "/evaluate" not in url)
        return Evaluation.objects.get().lines.get()

    def test_nothing_changes_before_accepting(self):
        self.write("سرعة تفيذ العميله")
        self.panel.locator(".fx-word").first.wait_for()
        self.assertEqual(self.note.input_value(), "سرعة تفيذ العميله")
        self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), 320)
        self.panel.locator(".fx-word").nth(1).click()   # this one stays as it was typed
        self.panel.get_by_text("اعتمد التصحيح").click()
        self.assertEqual(self.note.input_value(), "سرعة تنفيذ العميله")
        self.save()
        line = self.saved()
        self.assertEqual((line.note, line.typed_note), ("سرعة تنفيذ العميله", "سرعة تفيذ العميله"))

    def test_put_back(self):
        self.write("سرعة تفيذ")
        self.panel.get_by_text("اعتمد التصحيح").click()
        self.panel.get_by_text("رجّع كلامي").click()
        self.save()
        line = self.saved()
        self.assertEqual((line.note, line.typed_note), ("سرعة تفيذ", ""))

    def test_opposite_meaning_is_a_question(self):
        self.write("افاد بعد استلامه")
        self.panel.get_by_text("أيوه، «بعدم").click()
        self.assertEqual(self.note.input_value(), "افاد بعدم استلامه")

    def test_saving_waits_for_the_answer_then_goes_on(self):
        self.write("سرعة تفيذ")
        self.panel.locator(".fx-word").wait_for()
        self.page.click("#foldAll")   # everything closed: «حفظ» brings the note up
        self.save()
        self.assertFalse(Evaluation.objects.exists())
        self.panel.get_by_text("اعتمد التصحيح").click()   # and saves by itself
        self.assertEqual(self.saved().note, "سرعة تنفيذ")

    def test_saving_again_keeps_the_text_as_typed(self):
        self.write("سرعة تفيذ")
        self.panel.locator(".fx-word").wait_for()
        self.save()
        self.panel.locator(".nudge").wait_for()
        self.save()
        self.assertEqual(self.saved().note, "سرعة تفيذ")

    def test_no_answer_never_stops_the_saving(self):
        self.asked.side_effect = lambda settings, text: None
        self.write("سرعة تفيذ")
        self.panel.get_by_text("مش متاح دلوقتي").wait_for()
        self.save()
        self.assertEqual(self.saved().note, "سرعة تفيذ")

    def test_draft_on_the_phone_keeps_what_was_typed(self):
        self.write("سرعة تفيذ")
        self.panel.get_by_text("اعتمد التصحيح").click()
        self.page.wait_for_timeout(900)   # the draft is written half a second later
        self.open()
        self.page.locator(".draft-box").wait_for()
        self.save()
        line = self.saved()
        self.assertEqual((line.note, line.typed_note), ("سرعة تنفيذ", "سرعة تفيذ"))
