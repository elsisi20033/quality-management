"""The app's name, color and logo (brand.py), set in «الإعدادات العامة»: changing them changes the pages, the
phone's home-screen icon and the web manifest, with no restart."""
import io
import json
import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from PIL import Image

from .. import brand, general
from ..models import GeneralSettings
from .helpers import LoggedIn, setUpModule, tearDownModule  # noqa: F401  (run before / after this file's tests)


def png(color="red", size=(400, 200)):
    """A small picture as an upload, with an empty (see-through) margin around a coloured box."""
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    im.paste(Image.new("RGBA", (size[0] // 2, size[1] // 2), color), (size[0] // 4, size[1] // 4))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return SimpleUploadedFile("logo.png", buf.getvalue(), content_type="image/png")


class BrandTests(LoggedIn):
    def setUp(self):
        media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        self.enterContext(override_settings(MEDIA_ROOT=media))
        self.addCleanup(general.forget)

    def save(self, **values):
        s = GeneralSettings.get()
        for k, v in values.items():
            setattr(s, k, v)
        s.save()

    def test_plain_name_and_icons_at_first(self):
        r = self.client.get(reverse("dashboard"))
        self.assertContains(r, "إدارة الجودة")
        self.assertContains(r, reverse("manifest"))
        self.assertIsNone(brand.brand_logo()["brand_logo"])
        icon = self.client.get(reverse("brand_icon", args=["icon-192"]))
        self.assertEqual(icon.status_code, 200)
        self.assertEqual(Image.open(io.BytesIO(b"".join(icon.streaming_content))).size, (192, 192))
        self.assertEqual(self.client.get(reverse("brand_icon", args=["nope"])).status_code, 404)
        self.assertEqual(self.client.get(reverse("brand_logo")).status_code, 404)

    def test_changing_the_name_and_color_changes_the_pages_and_the_manifest(self):
        self.save(app_name="جودة المطاعم", theme_color="#123456")
        page = self.client.get(reverse("dashboard"))
        self.assertContains(page, "جودة المطاعم")
        self.assertContains(page, 'content="#123456"')
        manifest = json.loads(self.client.get(reverse("manifest")).content)
        self.assertEqual((manifest["name"], manifest["theme_color"]), ("جودة المطاعم", "#123456"))
        self.client.logout()   # the login page and the manifest work before anyone signs in
        self.assertContains(self.client.get(reverse("login")), "جودة المطاعم")
        self.assertEqual(self.client.get(reverse("manifest")).status_code, 200)

    def test_uploading_a_logo_from_the_page_makes_the_icons_from_it(self):
        from .test_general import GeneralSettingsTests
        data = GeneralSettingsTests.form(self)
        data["logo"] = png("blue")
        r = self.client.post(reverse("general_settings"), data)
        self.assertEqual(r.status_code, 302)
        logo = brand.brand_logo()
        self.assertTrue(logo["brand_logo"].startswith(reverse("brand_logo")))
        self.assertContains(self.client.get(reverse("dashboard")), logo["brand_logo"])
        icon = Image.open(brand.icon_file("icon-512")).convert("RGB")
        self.assertEqual(icon.size, (512, 512))
        self.assertEqual(icon.getpixel((256, 256)), (0, 0, 255))   # the logo in the middle …
        self.assertEqual(icon.getpixel((2, 2)), (255, 255, 255))   # … on white
        web = Image.open(io.BytesIO(b"".join(self.client.get(reverse("brand_logo")).streaming_content)))
        self.assertEqual(web.size, (200, 100))   # the empty margin is cut off

    def test_wrong_color_is_refused(self):
        from .test_general import GeneralSettingsTests
        r = self.client.post(reverse("general_settings"), GeneralSettingsTests.form(self, theme_color="red"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(GeneralSettings.get().theme_color, "#0d7f63")
