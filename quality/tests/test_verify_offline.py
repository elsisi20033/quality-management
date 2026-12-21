"""«اتنفذ فعلاً؟» with no connection, in a real browser: the answers wait on the phone and upload on their own when
the connection is back (verify.js, offline.js). Skipped without Playwright, like test_mobile_layout.py."""
import datetime
import os
import unittest

from django.contrib.auth.models import User
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from ..models import Branch, CorrectiveAction, Evaluation, EvaluationLine
from .helpers import setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class VerifyOfflineTests(StaticLiveServerTestCase):

    def setUp(self):
        # Playwright runs its own event loop; Django's database calls are safe here (one thread per test)
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
        user = User.objects.create_superuser("phone", "", "x")
        branch = Branch.objects.create(name="فرع التجربة")
        today = timezone.localdate()
        older = Evaluation.objects.create(branch=branch, date=today - datetime.timedelta(days=5), created_by=user,
                                          status="closed")
        self.visit = Evaluation.objects.create(branch=branch, date=today, created_by=user, status="approved")
        self.first, self.second = [
            CorrectiveAction.objects.create(
                evaluation=older, preventive="جدول تنظيف", updated_at=timezone.now(), review="accepted",
                line=EvaluationLine.objects.create(evaluation=older, item_name=name, max_score=2, rating=0,
                                                   problem=True))
            for name in ("نظافة الثلاجة", "نظافة الأرضية")]
        client = Client()
        client.force_login(user)
        self.session = client.cookies["sessionid"].value

    def pick(self, page, action, value, note=""):
        page.check(f"input[name=verify_{action.pk}][value={value}]")
        page.fill(f"input[name=verify_note_{action.pk}]", note)

    def test_saved_with_no_connection_and_uploaded_when_it_is_back(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None)
            # No service worker: it fetches the empty forms in the background, and the test server answers them all
            # over one SQLite connection, where requests at the same moment can break each other's sign-in.
            context = browser.new_context(viewport={"width": 320, "height": 640}, service_workers="block")
            context.add_cookies([{"name": "sessionid", "value": self.session, "url": self.live_server_url}])
            page = context.new_page()
            page.goto(self.live_server_url + reverse("detail", args=[self.visit.pk]), wait_until="networkidle")
            bar, save = page.locator("#syncBar"), page.locator("#verifyForm .acts .btn")

            context.set_offline(True)
            self.pick(page, self.first, "not_done", "مش متعلق")
            save.click()
            expect(bar).to_contain_text("تأكيد إجراءات")
            self.first.refresh_from_db()
            self.assertEqual(self.first.verify, "")          # still only on the phone
            # someone else marks the other action meanwhile: the late upload must not undo it
            CorrectiveAction.objects.filter(pk=self.second.pk).update(verify="done", verify_in=self.visit)

            context.set_offline(False)
            expect(page.locator(".toast.success")).to_contain_text("اترفع تأكيد إجراءات")
            expect(bar).to_be_hidden()
            self.first.refresh_from_db()
            self.second.refresh_from_db()
            self.assertEqual((self.first.verify, self.first.verify_note), ("not_done", "مش متعلق"))
            self.assertEqual(self.second.verify, "done")

            # with a connection it saves at once and the page opens again with the answer
            page.reload(wait_until="networkidle")
            self.pick(page, self.first, "done")
            save.click()
            expect(page.locator(".toast.success")).to_contain_text("اتحفظ التأكد")
            page.wait_for_load_state("networkidle")
            self.first.refresh_from_db()
            self.assertEqual(self.first.verify, "done")

            # the actions can't be checked any more when the upload arrives: it is refused, said, then hidden
            context.set_offline(True)
            self.pick(page, self.first, "not_done")
            save.click()
            expect(bar).to_contain_text("تأكيد إجراءات")
            Evaluation.objects.filter(pk=self.first.evaluation_id).update(deleted_at=timezone.now())
            context.set_offline(False)
            expect(bar).to_contain_text("مابقاش متاح")
            bar.get_by_role("button", name="تمام").click()
            expect(bar).to_be_hidden()
            browser.close()
