"""The page people see while a new version is installed (updating.py): its words come from «الإعدادات العامة», it is
written where nginx finds it, and nginx sends it when the app doesn't answer."""
import re
import shutil
import tempfile
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from .. import general, updating
from ..general_page import GeneralForm
from ..models import GeneralSettings
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)
from .test_brand import png


class UpdatingPageTests(LoggedIn):
    def setUp(self):
        media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        self.enterContext(override_settings(MEDIA_ROOT=media, MEDIA_ACCEL_PREFIX="/_protected_media/"))
        self.addCleanup(general.forget)

    def save_section(self, **values):
        """Saves «رسالة وقت التحديث» from its settings page."""
        form = GeneralForm(instance=GeneralSettings.get(), only=["updating"])
        data = {name: form[name].value() for name in form.fields}
        return self.client.post(reverse("general_settings") + "?s=updating", {**data, **values})

    def test_starting_the_app_writes_the_page(self):
        call_command("write_updating_page", verbosity=0, stdout=open("/dev/null", "w"))
        text = updating.page_file().read_text(encoding="utf-8")
        self.assertIn("جاري تحديث البرنامج", text)
        self.assertEqual(updating.page_file().stat().st_mode & 0o777, 0o644)   # nginx, another user, can read it

    def test_changing_the_settings_changes_the_page(self):
        r = self.save_section(update_title="ثواني وراجعين", update_text="بنركّب نسخة جديدة", update_seconds=9)
        self.assertEqual(r.status_code, 302)
        text = updating.page_file().read_text(encoding="utf-8")
        self.assertIn("ثواني وراجعين", text)
        self.assertIn("بنركّب نسخة جديدة", text)
        self.assertIn("9 * 1000", text)

    def test_words_from_the_settings_cannot_become_code(self):
        self.save_section(update_title='<!--#include file="x" --><b>')
        text = updating.page_file().read_text(encoding="utf-8")
        self.assertNotIn("<!--#include", text)
        self.assertNotIn("<b>", text)

    def test_the_page_asks_the_app_for_nothing_it_needs(self):
        s = GeneralSettings.get()
        s.logo = png()
        s.save()
        text = updating.page()
        self.assertIn('src="data:image/png;base64,', text)
        self.assertNotRegex(text, r'(src|href)="(/|http)')

    def test_a_folder_that_cannot_be_written_stops_nothing(self):
        updating.page_file().parent.write_text("a file where the folder should be")
        with self.assertLogs("quality.updating", "ERROR"):
            r = self.save_section(update_title="عنوان")
        self.assertEqual(r.status_code, 302)
        self.assertEqual(GeneralSettings.get().update_title, "عنوان")

    def test_nothing_is_written_without_nginx(self):
        with self.settings(MEDIA_ACCEL_PREFIX=""):
            self.assertFalse(updating.write())
        self.assertFalse(updating.page_file().exists())


class NginxTests(SimpleTestCase):
    """deploy/nginx/default.conf (CI also runs it in a real nginx, in the docker job)."""

    def setUp(self):
        self.text = (Path(settings.BASE_DIR) / "deploy" / "nginx" / "default.conf").read_text(encoding="utf-8")

    def test_the_apps_pages_answer_with_the_updating_page(self):
        for place in ("/ ", "~ ^/(login|invite|oauth)/ "):
            block = re.search(r"location " + re.escape(place) + r"\{(.*?)\n    \}", self.text, re.S).group(1)
            self.assertIn("error_page 502 =503 /_updating", block, place)

    def test_nginx_looks_where_the_app_writes(self):
        self.assertIn("root /data/media;", self.text)
        self.assertIn(f"try_files /{updating.page_file().relative_to(settings.MEDIA_ROOT).as_posix()} ", self.text)
