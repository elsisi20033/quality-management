"""How many requests an API key may make in a minute (quality/api/limit.py), from «الحماية وسجل الدخول»."""
import datetime

from django.test import Client
from django.utils import timezone

from .. import security
from ..api.limit import count_use
from ..models import ApiToken, SecuritySettings
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class ApiLimitTests(LoggedIn):
    def setUp(self):
        self.token, self.key = ApiToken.issue("مفتاح", self.admin_user)
        self.limit(10)
        self.addCleanup(security._cache.update, s=None)

    def limit(self, most):
        SecuritySettings.objects.update(api_per_minute=most)
        security._cache["s"] = None

    def allowed(self, times, now):
        return sum(count_use(self.token, now) for _ in range(times))

    def test_the_key_waits_for_the_next_minute(self):
        now = timezone.now().replace(second=5)
        self.assertEqual(self.allowed(15, now), 10)
        self.assertEqual(self.allowed(15, now + datetime.timedelta(minutes=1)), 10)
        self.token.refresh_from_db()
        self.assertEqual((self.token.uses, self.token.minute_uses), (20, 10))

    def test_the_setting_changes_it(self):
        self.limit(12)
        self.assertEqual(self.allowed(15, timezone.now()), 12)

    def test_each_key_has_its_own_count(self):
        now = timezone.now()
        self.allowed(15, now)
        other, _ = ApiToken.issue("تاني", self.admin_user)
        self.assertTrue(count_use(other, now))

    def test_the_answer_says_to_wait(self):
        ask = Client(headers={"Authorization": f"Bearer {self.key}"})
        answers = [ask.get("/api/v1/branches") for _ in range(25)]   # more than two minutes' worth
        self.assertEqual(answers[0].status_code, 200)
        refused = [r for r in answers if r.status_code == 429]
        self.assertTrue(refused)
        self.assertEqual(refused[0]["Retry-After"], "60")
        self.assertIn("one minute", refused[0].json()["error"])
