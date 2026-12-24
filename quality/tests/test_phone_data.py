"""What stays on the phone (offline.js), in a real browser: signing out clears unfinished complaints, old drafts go by
themselves, and what one person saved isn't uploaded by another. Skipped without Playwright, like
test_mobile_layout.py."""
import os
import unittest

from django.contrib.auth.models import User
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client
from django.urls import reverse

from .helpers import setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

KEYS = """() => new Promise((done) => { const r = indexedDB.open('quality-offline', 1);
  r.onsuccess = () => { const q = r.result.transaction('drafts').objectStore('drafts').getAllKeys();
    q.onsuccess = () => { r.result.close(); done(q.result.map((k) => k.split('|')[1])); }; }; })"""
MAKE_OLD = """() => new Promise((done) => { const r = indexedDB.open('quality-offline', 1);
  r.onsuccess = () => { const t = r.result.transaction('drafts', 'readwrite'), s = t.objectStore('drafts');
    const q = s.get(QAOffline.user + '|old');
    q.onsuccess = () => s.put({ ...q.result, savedAt: Date.now() - 15 * 864e5 });
    t.oncomplete = () => { r.result.close(); done(); }; }; })"""


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class PhoneDataTests(StaticLiveServerTestCase):

    def session_of(self, name):
        client = Client()
        client.force_login(User.objects.create_superuser(name, "", "x"))
        return {"name": "sessionid", "value": client.cookies["sessionid"].value, "url": self.live_server_url}

    def setUp(self):
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"   # as in test_verify_offline.py

    def test_drafts_and_uploads_belong_to_one_person(self):
        first, second = self.session_of("first"), self.session_of("second")
        page_url = self.live_server_url + reverse("notifications")
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None)
            context = browser.new_context(service_workers="block")
            context.add_cookies([first])
            page = context.new_page()
            page.goto(page_url, wait_until="networkidle")
            page.evaluate("""async () => { await QAOffline.saveDraft('complaint', { kind: 'complaint' });
                await QAOffline.saveDraft('visit', {}); await QAOffline.saveDraft('old', {}); }""")
            page.evaluate(MAKE_OLD)
            page.goto(page_url, wait_until="networkidle")
            self.assertEqual(set(page.evaluate(KEYS)), {"complaint", "visit"})   # the old one is gone

            # somebody else signs in while this page is still open: nothing is uploaded in their name
            context.add_cookies([second])
            answer = page.evaluate("() => QAOffline.send([['notes', 'x']], { offline: true })")
            self.assertEqual(answer, {"login": True})
            context.add_cookies([first])

            page.evaluate("""() => document.querySelector('form[action$="/logout/"]').requestSubmit()""")
            page.wait_for_url("**/login/**")
            self.assertEqual(page.evaluate(KEYS), ["visit"])
            browser.close()
