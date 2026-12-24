"""The dashboard's warning about the automatic backups, and what the Claude link says of them (monitor/services.py)."""
import os
import tempfile
import time
from unittest import mock

from django.urls import reverse

from .. import monitor
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


class BackupAlertTests(LoggedIn):

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = folder.name
        self.use(self.root)

    def use(self, folder):
        patch = mock.patch.dict(os.environ, {"MONITOR_BACKUPS_DIR": folder})
        patch.start()
        self.addCleanup(patch.stop)

    def backup(self, hours_ago):
        env = os.path.join(self.root, "auto", "prod")
        os.makedirs(env, exist_ok=True)
        with open(os.path.join(env, "LAST_OK"), "w") as f:
            f.write("ok\n")
        at = time.time() - hours_ago * 3600
        os.utime(os.path.join(env, "LAST_OK"), (at, at))

    def test_a_folder_that_cannot_be_opened_shows_on_the_dashboard(self):
        self.use(os.path.join(self.root, "not-here"))
        self.assertEqual(monitor.backup_alerts()[0]["level"], "bad")
        self.assertContains(self.client.get(reverse("dashboard")), "مش قادر يفتح فولدر النسخ")

    def test_no_backup_yet_a_fresh_one_and_an_old_one(self):
        self.assertIn("مفيش", monitor.backup_alerts()[0]["text"])
        self.backup(1)
        self.assertEqual(monitor.backup_alerts(), [])
        self.assertNotContains(self.client.get(reverse("dashboard")), "🗄 النسخ الاحتياطية")
        self.backup(24 * 10)
        self.assertEqual(monitor.backup_alerts()[0]["level"], "bad")
        self.assertContains(self.client.get(reverse("dashboard")), "🗄 النسخ الاحتياطية")

    def test_without_the_folder_the_last_reading_is_used(self):
        self.backup(1)
        monitor.record()
        self.use(os.path.join(self.root, "not-here"))   # as in the Claude link's own container
        seen = monitor.last_backups()
        self.assertTrue(seen["readable"])
        self.assertEqual(seen["auto"][0]["env"], "prod")
        self.assertIsNotNone(seen["read_at"])

    def test_the_monthly_try_of_restoring(self):
        self.backup(1)
        prod = os.path.join(self.root, "auto", "prod")

        def tried(name, days_ago):
            with open(os.path.join(prod, name), "w") as f:
                f.write("2026-12-01T05:00:00+02:00\npg_restore of db.dump\n")
            at = time.time() - days_ago * 86400
            os.utime(os.path.join(prod, name), (at, at))

        tried("RESTORE_OK", 3)
        self.assertEqual(monitor.backup_alerts(), [])
        self.assertContains(self.client.get(reverse("server")), "نجحت من")
        tried("RESTORE_OK", 50)   # it stopped being tried
        self.assertEqual(monitor.backup_alerts()[0]["level"], "mid")
        tried("RESTORE_FAILED", 0)
        self.assertEqual(monitor.backup_alerts()[0]["level"], "bad")
        self.assertContains(self.client.get(reverse("dashboard")), "تجربة استرجاع النسخة فشلت")
